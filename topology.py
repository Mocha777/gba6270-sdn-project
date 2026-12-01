#!/usr/bin/env python3
"""GBA 6270 lab network (complete; you run it and explain it, you do not need to change it).

Builds the pretend facility network:
  s1 (access switch):   eng1, eng2, iot1, iot2, mgmt1, guest1
  s2 (services switch): collector, app1, mon1
  s1 <-> s2 uplink:     limited to 10 Mbps with an Open vSwitch HTB queue (the QoS bottleneck)

It also disables IPv6, sets both switches to fail-secure, creates the port mirror to mon1,
and starts the lab services (collector on UDP 5005; web on TCP 80, SSH-style listener on TCP 22
and iperf3 on TCP 5201 on app1).

Usage (run inside the lab VM):
  sudo python3 topology.py               # normal mode: Ryu controller must already be running
  sudo python3 topology.py --direct      # fallback mode: no controller (apply_policy.py --direct)
  sudo python3 topology.py --userspace   # only if the Open vSwitch kernel module is missing
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time

from mininet.cli import CLI
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
from labcommon import STATE_FILE, chown_to_user, load_config  # noqa: E402

PY = "/usr/bin/python3"


def sh(cmd):
    return subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True).stdout.strip()


def build(args):
    cfg = load_config()
    datapath = "user" if args.userspace else "kernel"
    net = Mininet(controller=None, autoSetMacs=True, autoStaticArp=False, waitConnected=False)

    if not args.direct:
        net.addController("c0", controller=RemoteController, ip="127.0.0.1",
                          port=cfg["controller"]["openflow_port"])

    switches = {}
    for name, s in cfg["switches"].items():
        switches[name] = net.addSwitch(name, cls=OVSSwitch, protocols="OpenFlow13",
                                       failMode="secure", datapath=datapath,
                                       dpid="%016x" % s["dpid"])

    # Hosts on s1 first, then hosts on s2, then the uplink (keeps port numbers predictable).
    hosts = {}
    for sw in ("s1", "s2"):
        for name, h in cfg["hosts"].items():
            if h["switch"] != sw:
                continue
            ip = (h["ip"] + "/16") if h["ip"] else None
            hosts[name] = net.addHost(name, ip=ip)
            net.addLink(hosts[name], switches[sw])
    uplink = net.addLink(switches["s1"], switches["s2"])
    return net, cfg, hosts, switches, uplink


def port_of(link, switch):
    intf = link.intf1 if link.intf1.node == switch else link.intf2
    return intf.name, switch.ports[intf]


def main():
    ap = argparse.ArgumentParser(description="Start the GBA 6270 lab network")
    ap.add_argument("--direct", action="store_true", help="fallback: no SDN controller")
    ap.add_argument("--userspace", action="store_true", help="use the user-space switch datapath")
    ap.add_argument("--no-cli", action="store_true", help="run without the Mininet prompt (stop with Ctrl+C)")
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("Run with sudo: sudo python3 topology.py")
    setLogLevel("info")
   # sh("mn -c >/dev/null 2>&1")

    net, cfg, hosts, sw, uplink = build(args)
    net.start()

    # Port names come from the link objects, not from guesses.
    s1_up, s1_up_no = port_of(uplink, sw["s1"])
    s2_up, s2_up_no = port_of(uplink, sw["s2"])
    mon_link = [l for l in net.links if hosts["mon1"] in (l.intf1.node, l.intf2.node)][0]
    mon_port, mon_port_no = port_of(mon_link, sw["s2"])

    # IPv6 off everywhere, so the IPv4-only policy scope is accurate.
    for h in net.hosts:
        h.cmd("sysctl -qw net.ipv6.conf.all.disable_ipv6=1 net.ipv6.conf.default.disable_ipv6=1")
    for s in net.switches:
        for intf in s.intfList():
            if intf.name != "lo":
                sh("sysctl -qw net.ipv6.conf.%s.disable_ipv6=1 2>/dev/null" % intf.name)
    hosts["mon1"].cmd("ip addr flush dev mon1-eth0")

    # 10 Mbps bottleneck on the s1 uplink: queue 0 = default, queue 1 = priority queue (min 3 Mbps).
    sh("ovs-vsctl -- --all destroy qos -- --all destroy queue >/dev/null 2>&1")
    out = sh("ovs-vsctl set port %s qos=@q -- "
             "--id=@q create qos type=linux-htb other-config:max-rate=10000000 queues:0=@q0 queues:1=@q1 -- "
             "--id=@q0 create queue other-config:max-rate=10000000 -- "
             "--id=@q1 create queue other-config:min-rate=3000000 other-config:max-rate=10000000 "
             "other-config:priority=1" % s1_up)
    info("*** QoS queues on %s created\n" % s1_up)

    state = {
        "mode": "direct" if args.direct else "controller",
        "datapath": "user" if args.userspace else "kernel",
        "s1_uplink": s1_up, "s1_uplink_no": s1_up_no,
        "s2_uplink": s2_up, "s2_uplink_no": s2_up_no,
        "mon1_port": mon_port, "mon1_port_no": mon_port_no,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)
    chown_to_user(STATE_FILE)

    # Port mirror: copy all traffic seen by s2 to mon1 (the software traffic monitor).
    info(sh("%s/mirror_setup.sh %s" % (KIT, mon_port)) + "\n")

    # Lab services.
    logs = os.path.join(KIT, "logs")
    www = os.path.join(logs, "www")
    os.makedirs(www, exist_ok=True)
    with open(os.path.join(www, "index.html"), "w") as f:
        f.write("<h1>app1: internal engineering application</h1>\n")
    hosts["collector"].cmd("%s %s/collector.py --out %s/collector_live.csv > %s/collector.log 2>&1 &"
                           % (PY, KIT, logs, logs))
    hosts["app1"].cmd("cd %s && %s -m http.server 80 > %s/app1_web.log 2>&1 &" % (www, PY, logs))
    hosts["app1"].cmd("%s %s/port_listener.py 22 > %s/app1_ssh.log 2>&1 &" % (PY, KIT, logs))
    hosts["app1"].cmd("iperf3 -s -D --logfile %s/app1_iperf3.log" % logs)
    for p in os.listdir(logs):
        chown_to_user(os.path.join(logs, p))

    info("\n*** Lab is up. Mode: %s, uplink %s (port %d), mon1 on %s (port %d)\n"
         % (state["mode"], s1_up, s1_up_no, mon_port, mon_port_no))
    if args.direct:
        info("*** Fallback mode: no controller. Apply a policy with: sudo python3 apply_policy.py --direct policies/v0_allow_all.json\n")
    else:
        info("*** Apply a policy from a second terminal: python3 apply_policy.py policies/v0_allow_all.json\n")
    info("*** Until a policy is applied, the switches drop all traffic (fail-secure).\n\n")

    try:
        if args.no_cli:
            signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
            while True:
                time.sleep(1)
        else:
            CLI(net)
    except KeyboardInterrupt:
        pass
    finally:
        sh("pkill -f collector.py; pkill -f iot_sensor.py; pkill -f port_listener.py; "
           "pkill -f 'http.server 80'; pkill iperf3")
        net.stop()
        if os.path.exists(STATE_FILE):
            os.remove(STATE_FILE)


if __name__ == "__main__":
    main()
