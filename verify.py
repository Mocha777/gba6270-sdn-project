#!/usr/bin/env python3
"""verify.py (SKELETON: add your tests): prove with real traffic that the network does what the policy says.

Usage:  python3 verify.py                 (tests the policy recorded in logs/applied_policy.json)
        python3 verify.py --label rollback
Each test runs a real command inside a lab host (with hostcmd) and compares the result with
what you expect. Results and both flow tables are saved to results/verify_<version>_<time>.txt.
Exit code 0 = all tests passed.
"""
import argparse
import os
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from labcommon import KIT_DIR, RESULTS_DIR, chown_to_user, host_of_ip, load_config, load_json  # noqa: E402

HOSTCMD = os.path.join(KIT_DIR, "hostcmd")


# ---------------------------------------------------------------- supplied: test helpers
def run(host, command, timeout=10):
    """Run a command inside a lab host. Returns (exit code, output)."""
    cmd = [HOSTCMD, host] + (shlex.split(command) if isinstance(command, str) else command)
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=timeout)
        return p.returncode, p.stdout.strip()
    except subprocess.TimeoutExpired:
        return 124, "timed out"


def tcp(src, dst_ip, port):
    """Can src open a TCP connection to dst_ip:port?"""
    return run(src, "nc -z -w 2 %s %d" % (dst_ip, port))


def http(src, dst_ip, port=80):
    """Can src load a web page from dst_ip?"""
    return run(src, "curl -s -o /dev/null -w %%{http_code} -m 3 http://%s:%d/" % (dst_ip, port))


def ping(src, dst_ip):
    return run(src, "ping -c 2 -W 1 %s" % dst_ip)


def udp(src, dst_ip, port):
    """Does a UDP packet from src arrive at dst_ip:port? (Captured on the destination host.)"""
    cfg = load_config()
    dst_host = host_of_ip(cfg, dst_ip)
    src_ip = cfg["hosts"][src]["ip"]
    cap = subprocess.Popen([HOSTCMD, dst_host, "timeout", "4", "tcpdump", "-n", "-c", "1", "-i",
                            dst_host + "-eth0", "udp and dst port %d and src host %s" % (port, src_ip)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    time.sleep(1.0)
    for _ in range(3):
        run(src, ["sh", "-c", "echo verify-probe | nc -u -w 1 %s %d" % (dst_ip, port)])
    out = cap.communicate()[0]
    return (0 if "1 packet captured" in out else 1), out.strip().splitlines()[-1] if out.strip() else ""


def flow_tables():
    sudo = [] if os.geteuid() == 0 else ["sudo"]
    out = []
    for s in ("s1", "s2"):
        p = subprocess.run(sudo + ["ovs-ofctl", "-O", "OpenFlow13", "dump-flows", s],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        out.append("=== %s flow table\n%s" % (s, p.stdout))
    return "\n".join(out)


# ---------------------------------------------------------------- team work: your tests (TODO)
# Write one positive (allowed) and one negative (blocked) test for every access rule.
# Each test is (id, description, expect, function):
#   expect=True  -> the traffic must SUCCEED
#   expect=False -> the traffic must be BLOCKED
# Helpers: tcp(src, ip, port)  http(src, ip)  ping(src, ip)  udp(src, ip, port)
TESTS = [
    # Engineering -> app1 TCP/80
    (
        "ENG-WEB+",
        "eng1 loads the app1 web page",
        True,
        lambda: http("eng1", "10.0.50.20")
    ),
    (
        "ENG-WEB-",
        "iot1 cannot load the app1 web page",
        False,
        lambda: http("iot1", "10.0.50.20")
    ),

    # Required QOS-BULK rule: Engineering -> app1 TCP/5201
    (
        "QOS-BULK+",
        "eng1 reaches app1 iperf3 port 5201",
        True,
        lambda: tcp("eng1", "10.0.50.20", 5201)
    ),
    (
        "QOS-BULK-",
        "guest1 cannot reach app1 iperf3 port 5201",
        False,
        lambda: tcp("guest1", "10.0.50.20", 5201)
    ),

    # Management -> app1 TCP/22
    (
        "MGMT-SSH+",
        "mgmt1 reaches the app1 SSH-style listener",
        True,
        lambda: tcp("mgmt1", "10.0.50.20", 22)
    ),
    (
        "MGMT-SSH-",
        "eng1 cannot reach the app1 SSH-style listener",
        False,
        lambda: tcp("eng1", "10.0.50.20", 22)
    ),

    # IoT -> collector UDP/5005
    (
        "IOT-COL+",
        "iot1 sends a UDP telemetry packet to collector",
        True,
        lambda: udp("iot1", "10.0.50.10", 5005)
    ),
    (
        "IOT-COL-",
        "eng1 cannot send UDP telemetry to collector",
        False,
        lambda: udp("eng1", "10.0.50.10", 5005)
    ),

    # Guest -> app1 TCP/80
    (
        "GUEST-WEB+",
        "guest1 loads the app1 web page",
        True,
        lambda: http("guest1", "10.0.50.20")
    ),
    (
        "GUEST-SSH-",
        "guest1 cannot reach the app1 SSH-style listener",
        False,
        lambda: tcp("guest1", "10.0.50.20", 22)
    ),

    # Mandatory security control: Guest -> Management must be blocked
    (
        "GUEST-MGMT-",
        "guest1 cannot ping mgmt1",
        False,
        lambda: ping("guest1", "10.0.30.31")
    ),
]

# Tests that apply only to one policy version, for example a rule added in policy-v2:
VERSION_TESTS = {
    # Before policy-v2, Management should not reach the app1 web service.
    "policy-v1": [
        (
            "MGMT-WEB-v1-",
            "mgmt1 cannot load the app1 web page before policy-v2",
            False,
            lambda: http("mgmt1", "10.0.50.20")
        ),
    ],

    # policy-v2 adds Management -> app1 TCP/80.
    "policy-v2": [
        (
            "MGMT-WEB-v2+",
            "mgmt1 loads the app1 web page in policy-v2",
            True,
            lambda: http("mgmt1", "10.0.50.20")
        ),
        (
            "MGMT-WEB-v2-",
            "mgmt1 cannot reach the app1 iperf3 port",
            False,
            lambda: tcp("mgmt1", "10.0.50.20", 5201)
        ),
    ],
}

# Connectivity check for policy-v0 (allow-all). Complete; you can keep it as it is.
CONNECTIVITY_TESTS = [
    ("C1", "guest1 reaches app1 web (allow-all)", True, lambda: http("guest1", "10.0.50.20")),
    ("C2", "iot1 reaches mgmt1 (allow-all)",      True, lambda: ping("iot1", "10.0.30.31")),
    ("C3", "eng1 reaches app1 iperf3 port 5201",  True, lambda: tcp("eng1", "10.0.50.20", 5201)),
]


# ---------------------------------------------------------------- driver (supplied)
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="", help="added to the results file name, e.g. rollback")
    args = ap.parse_args()
    applied_file = os.path.join(KIT_DIR, "logs", "applied_policy.json")
    if not os.path.exists(applied_file):
        sys.exit("No policy has been applied yet (logs/applied_policy.json is missing).")
    applied = load_json(applied_file)
    version = applied["version"]
    if version == "policy-v0":
        tests = CONNECTIVITY_TESTS
    else:
        tests = TESTS + (VERSION_TESTS.get(version) or [])

    lines = ["verify.py  policy %s (%s), QoS %s, applied %s, tested %s"
             % (version, applied["file"], applied["qos"], applied["applied_at"], time.strftime("%Y-%m-%d %H:%M:%S")), ""]
    passed = 0
    for tid, desc, expect, fn in tests:
        code, out = fn()
        ok = (code == 0) == expect
        passed += ok
        lines.append("%-4s %-6s %-52s expected %-7s got %-7s | %s" % (
            "PASS" if ok else "FAIL", tid, desc, "success" if expect else "blocked",
            "success" if code == 0 else "blocked", out.replace("\n", " ")[:70]))
    lines += ["", "%d of %d tests passed" % (passed, len(tests)), "", flow_tables()]
    report = "\n".join(lines)
    print("\n".join(lines[:len(tests) + 4]))

    os.makedirs(RESULTS_DIR, exist_ok=True)
    name = "verify_%s%s_%s.txt" % (version, ("_" + args.label) if args.label else "", time.strftime("%Y%m%d_%H%M%S"))
    path = os.path.join(RESULTS_DIR, name)
    with open(path, "w") as f:
        f.write(report + "\n")
    chown_to_user(path)
    print("Saved to results/%s" % name)
    sys.exit(0 if passed == len(tests) else 1)


if __name__ == "__main__":
    main()
