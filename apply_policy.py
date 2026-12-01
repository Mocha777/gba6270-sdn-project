#!/usr/bin/env python3
"""apply_policy.py (SKELETON: complete translate_rule): turn a JSON policy into OpenFlow rules on s1 and s2.

Normal mode (through the Ryu controller's northbound REST API):
    python3 apply_policy.py policies/policy.json             QoS intervention off
    python3 apply_policy.py policies/policy.json --qos on    rules with "queue": 1 use the priority queue
Fallback mode (no controller; approval required):
    sudo python3 apply_policy.py --direct policies/policy.json
Preview without changing anything:
    python3 apply_policy.py policies/policy.json --dry-run

Every apply replaces the whole policy: both switches are cleared, then the new rules are installed.
This is not transactional, so traffic is dropped for a moment during the replacement.

Priorities (highest wins):
  350  explicit deny rules from the JSON
  300  allow rules from the JSON (plus an automatic reverse rule for the replies)
  200  same-group traffic, if allow_intra_group is true
  100  default deny between groups (IPv4)
   50  allow all IPv4 (only for policy-v0, the connectivity check)
   10  ARP (address resolution, a documented limitation)
    0  drop everything else
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from labcommon import (KIT_DIR, RESULTS_DIR, chown_to_user, cidr_to_ryu, group_cidr,  # noqa: E402
                       load_config, load_json, load_state)
from validate_policy import validate  # noqa: E402

IP_PROTO = {"tcp": 6, "udp": 17, "icmp": 1}
NORMAL = [{"type": "OUTPUT", "port": "NORMAL"}]
DROP = []


# ---------------------------------------------------------------- supplied: REST helper
class RestController:
    """Talks to Ryu's ofctl_rest application (northbound REST API)."""

    def __init__(self, url):
        import requests
        self.requests = requests
        self.url = url.rstrip("/")

    def check(self):
        try:
            self.requests.get(self.url + "/stats/switches", timeout=3).raise_for_status()
        except Exception as e:  # noqa: BLE001
            sys.exit("Cannot reach the controller at %s (%s). Start it with ./start_controller.sh" % (self.url, e))

    def switches(self):
        return self.requests.get(self.url + "/stats/switches", timeout=5).json()

    def clear(self, dpid):
        r = self.requests.delete("%s/stats/flowentry/clear/%d" % (self.url, dpid), timeout=5)
        r.raise_for_status()

    def add(self, dpid, flow):
        body = dict(flow, dpid=dpid)
        r = self.requests.post(self.url + "/stats/flowentry/add", data=json.dumps(body), timeout=5)
        if r.status_code != 200:
            sys.exit("Controller rejected flow %s: HTTP %d %s" % (json.dumps(body), r.status_code, r.text))

    def dump(self, dpid):
        return self.requests.get("%s/stats/flow/%d" % (self.url, dpid), timeout=5).json()


# ---------------------------------------------------------------- supplied: fallback helper
OFCTL_FIELDS = {"eth_type": "dl_type", "ip_proto": "nw_proto", "ipv4_src": "nw_src",
                "ipv4_dst": "nw_dst", "tcp_src": "tcp_src", "tcp_dst": "tcp_dst",
                "udp_src": "udp_src", "udp_dst": "udp_dst"}


class DirectSwitches:
    """Fallback: installs the same flows with ovs-ofctl. There is no controller service and no
    northbound API; this Python program makes the control decisions itself."""

    names = {1: "s1", 2: "s2"}

    def check(self):
        if os.geteuid() != 0:
            sys.exit("Direct mode needs sudo: sudo python3 apply_policy.py --direct ...")

    def run(self, *args):
        p = subprocess.run(["ovs-ofctl", "-O", "OpenFlow13"] + list(args), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True)
        if p.returncode != 0:
            sys.exit("ovs-ofctl %s failed: %s" % (" ".join(args), p.stdout))
        return p.stdout

    def clear(self, dpid):
        self.run("del-flows", self.names[dpid])

    @staticmethod
    def to_ofctl(flow):
        parts = ["cookie=%d" % flow.get("cookie", 0), "priority=%d" % flow["priority"]]
        for k, v in flow.get("match", {}).items():
            if k == "eth_type":
                v = "0x%04x" % v
            parts.append("%s=%s" % (OFCTL_FIELDS[k], v))
        acts = []
        for a in flow.get("actions", []):
            if a["type"] == "OUTPUT":
                acts.append("normal" if a["port"] == "NORMAL" else "output:%s" % a["port"])
            elif a["type"] == "SET_QUEUE":
                acts.append("set_queue:%d" % a["queue_id"])
        return ",".join(parts) + ",actions=" + (",".join(acts) if acts else "drop")

    def add(self, dpid, flow):
        self.run("add-flow", self.names[dpid], self.to_ofctl(flow))

    def dump(self, dpid):
        return self.run("dump-flows", self.names[dpid])


# ---------------------------------------------------------------- supplied: fixed rules
def baseline_flows(policy, config, cookie):
    """Rules every policy gets: ARP, default deny or allow-all, same-group traffic, final drop."""
    flows = [
        {"priority": 0, "match": {}, "actions": DROP},
        {"priority": 10, "match": {"eth_type": 0x0806}, "actions": NORMAL},
    ]
    if policy["default_inter_group_action"] == "allow":
        flows.append({"priority": 50, "match": {"eth_type": 0x0800}, "actions": NORMAL})
    else:
        flows.append({"priority": 100, "match": {"eth_type": 0x0800}, "actions": DROP})
    if policy["allow_intra_group"]:
        for g in config["groups"]:
            c = cidr_to_ryu(group_cidr(config, g))
            flows.append({"priority": 200, "match": {"eth_type": 0x0800, "ipv4_src": c, "ipv4_dst": c},
                          "actions": NORMAL})
    for f in flows:
        f["cookie"] = cookie
    return flows


def address(rule, side, config):
    """Ryu address for the rule's src or dst: a group block (addr/mask) or one host address."""
    if side in rule:
        return cidr_to_ryu(group_cidr(config, rule[side]))
    return rule[side + "_ip"]


def qos_actions(state):
    """Actions for telemetry on s1 when QoS is on: priority queue 1, then the uplink port.
    (An explicit output port is used instead of NORMAL, so the queue assignment is reliable.)"""
    return [{"type": "SET_QUEUE", "queue_id": 1}, {"type": "OUTPUT", "port": state["s1_uplink_no"]}]


# ---------------------------------------------------------------- team work: rule translation (TODO)
def translate_rule(rule, config):
    """Return a list of OpenFlow flows for one JSON rule."""

    src = address(rule, "src", config)
    dst = address(rule, "dst", config)
    protocol = rule["protocol"]

    match = {
        "eth_type": 0x0800,
        "ipv4_src": src,
        "ipv4_dst": dst,
    }

    if protocol != "any":
        match["ip_proto"] = IP_PROTO[protocol]

        if protocol in ("tcp", "udp"):
            match[protocol + "_dst"] = rule["dst_port"]

    if rule["action"] == "allow":
        priority = 300
        actions = NORMAL
    else:
        priority = 350
        actions = DROP

    flows = [
        {
            "priority": priority,
            "match": match,
            "actions": actions,
            "rule_id": rule["id"],
        }
    ]

    # OpenFlow rules are stateless, so allow rules need a reply rule.
    if rule["action"] == "allow":
        reply_match = dict(match)
        reply_match["ipv4_src"] = match["ipv4_dst"]
        reply_match["ipv4_dst"] = match["ipv4_src"]

        if protocol in ("tcp", "udp"):
            reply_match.pop(protocol + "_dst", None)
            reply_match[protocol + "_src"] = rule["dst_port"]

        flows.append(
            {
                "priority": 300,
                "match": reply_match,
                "actions": NORMAL,
                "rule_id": rule["id"] + "-reply",
            }
        )

    return flows

# ---------------------------------------------------------------- driver (supplied)
def build_all(policy, config, state, qos_on):
    cookie = int(policy["version"].split("-v")[1])
    per_switch = {1: baseline_flows(policy, config, cookie), 2: baseline_flows(policy, config, cookie)}
    for rule in policy["rules"]:
        for flow in translate_rule(rule, config):
            flow["cookie"] = cookie
            rid = flow.pop("rule_id", rule["id"])
            to_services = ("dst" in rule and rule["dst"] == "services") or \
                          ("dst_ip" in rule and rule["dst_ip"].startswith("10.0.50."))
            for dpid in (1, 2):
                f = dict(flow)
                if (qos_on and dpid == 1 and rule.get("queue") == 1 and to_services
                        and not rid.endswith("-reply") and rule["action"] == "allow"):
                    f["actions"] = qos_actions(state)
                f["_id"] = rid
                per_switch[dpid].append(f)
    return per_switch


def main():
    ap = argparse.ArgumentParser(description="Apply a JSON policy to the lab switches")
    ap.add_argument("policy")
    ap.add_argument("--direct", action="store_true", help="fallback: install with ovs-ofctl, no controller")
    ap.add_argument("--qos", choices=["on", "off"], default="off", help="traffic-management intervention")
    ap.add_argument("--dry-run", action="store_true", help="print the flows, change nothing")
    args = ap.parse_args()

    config = load_config()
    policy = load_json(args.policy)
    errors = validate(policy)
    if errors:
        print("REFUSED: %s is invalid, nothing was changed." % args.policy)
        for e in errors:
            print("  - " + e)
        sys.exit(1)

    state = load_state() if not args.dry_run else {"s1_uplink_no": 7, "mode": "controller"}
    if not args.dry_run and state["mode"] == "direct" and not args.direct:
        sys.exit("The lab was started with --direct (no controller). Use: sudo python3 apply_policy.py --direct ...")
    per_switch = build_all(policy, config, state, args.qos == "on")

    if args.dry_run:
        for dpid, flows in per_switch.items():
            print("--- s%d (%d flows)" % (dpid, len(flows)))
            for f in sorted(flows, key=lambda f: -f["priority"]):
                print("  %3d  %-14s match=%s actions=%s" % (f["priority"], f.get("_id", "(fixed)"),
                                                           json.dumps(f["match"]), json.dumps(f["actions"])))
        return

    backend = DirectSwitches() if args.direct else RestController(config["controller"]["rest_url"])
    backend.check()
    if not args.direct:
        connected = backend.switches()
        if sorted(connected) != [1, 2]:
            sys.exit("Expected switches 1 and 2 connected to the controller, found %s. Is topology.py running?" % connected)

    t0 = time.time()
    for dpid, flows in per_switch.items():
        backend.clear(dpid)
        for f in flows:
            backend.add(dpid, {k: v for k, v in f.items() if not k.startswith("_")})
    took = time.time() - t0

    applied = {"version": policy["version"], "file": os.path.relpath(os.path.abspath(args.policy), KIT_DIR),
               "qos": args.qos, "mode": "direct" if args.direct else "controller",
               "applied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "flows": {("s%d" % d): len(f) for d, f in per_switch.items()}}
    path = os.path.join(KIT_DIR, "logs", "applied_policy.json")
    with open(path, "w") as fh:
        json.dump(applied, fh, indent=2)
    chown_to_user(path)

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out = os.path.join(RESULTS_DIR, "applied_%s_%s.txt" % (policy["version"], time.strftime("%Y%m%d_%H%M%S")))
    with open(out, "w") as fh:
        fh.write("Applied %s (%s), QoS %s, mode %s, %.2f s\n\n" % (args.policy, policy["version"], args.qos,
                                                                    applied["mode"], took))
        for dpid in (1, 2):
            fh.write("=== s%d flow table\n" % dpid)
            d = backend.dump(dpid)
            fh.write(d if isinstance(d, str) else json.dumps(d, indent=1))
            fh.write("\n")
    chown_to_user(out)
    print("APPLIED %s (%s), QoS %s: s1 %d flows, s2 %d flows in %.2f s. Flow tables saved to %s"
          % (args.policy, policy["version"], args.qos, len(per_switch[1]), len(per_switch[2]), took,
             os.path.relpath(out, KIT_DIR)))


if __name__ == "__main__":
    main()
