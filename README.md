# GBA 6270 SDN Starter Kit

This kit runs the final-project lab: a small pretend facility network inside one Linux virtual machine. A JSON policy file, applied by your Python code through the Ryu SDN controller, decides who can talk to whom.

To install it, follow the **GBA 6270 Lab Setup Guide** (posted in Canvas next to this kit). The short version:

```bash
./install.sh          # once: installs Mininet, Open vSwitch, Ryu and the tools (5-15 minutes)
./setup_check.sh      # every check should say PASS
```

## Daily start order (two terminals)

| Terminal | Command | Leave it running? |
|---|---|---|
| 1 | `./start_controller.sh` | Yes: this is the Ryu controller |
| 2 | `sudo python3 topology.py` | Yes: this is the network (the `mininet>` prompt) |
| 3 | `python3 apply_policy.py policies/v0_allow_all.json` then your work | Your working terminal |

Until a policy has been applied, the switches drop all traffic. This is fail-secure behavior and it is expected.

To stop, type `exit` at the `mininet>` prompt and press Ctrl+C in terminal 1. After a crash, run `./reset.sh`.

## The lab network

| Switch | Host | IP address | Group | Runs |
|---|---|---|---|---|
| s1 (access) | eng1, eng2 | 10.0.10.11, 10.0.10.12 | engineering | clients |
| s1 | iot1, iot2 | 10.0.20.21, 10.0.20.22 | iot | iot_sensor.py |
| s1 | mgmt1 | 10.0.30.31 | management | admin workstation |
| s1 | guest1 | 10.0.40.41 | guest | untrusted client |
| s2 (services) | collector | 10.0.50.10 | services | collector.py, UDP 5005 |
| s2 | app1 | 10.0.50.20 | services | web TCP 80, SSH-style listener TCP 22, iperf3 TCP 5201 |
| s2 | mon1 | no IP | services | port-mirror destination (traffic monitor) |

All hosts use a /16 mask on one Layer-2 network. Each group is a /24 address block that is used only for policy matching. IPv6 is disabled. The uplink between s1 and s2 (s1-eth7 to s2-eth4) is limited to 10 Mbps. Queue 0 is the default queue, and queue 1 is a priority queue with a guaranteed minimum of 3 Mbps.

## Files

| File | State | What you do with it |
|---|---|---|
| `topology.py` | complete | Run it and explain it |
| `lab_config.json`, `labcommon.py` | complete | Read them (groups, hosts, helpers) |
| `policy_schema.json` | complete | Your policies must follow it |
| `policies/v0_allow_all.json` | complete | Connectivity check only |
| `policies/examples/` | examples | An example policy-v1 and a deliberately invalid policy |
| `validate_policy.py` | **skeleton** | Write the TODO checks |
| `apply_policy.py` | **skeleton** | Write `translate_rule()` (JSON rule to flows, plus reverse rules) |
| `verify.py` | **skeleton** | Write positive and negative tests for every rule |
| `rollback.sh` | complete | Run it, explain it, demonstrate it |
| `mirror_setup.sh` | complete | Port mirror to mon1. Run it, explain it, capture evidence |
| `hostcmd` | complete | Run a command inside a host: `hostcmd eng1 ping -c2 10.0.50.20` |
| `iot_sensor.py`, `collector.py` | complete | Timestamped telemetry |
| `qos_experiment.sh`, `analyze.py` | complete | Congestion runs and statistics |
| `setup_check.sh`, `reset.sh`, `install.sh`, `start_controller.sh` | complete | Setup and cleanup |

## Everyday commands

```bash
python3 validate_policy.py policies/policy.json          # check before applying
python3 apply_policy.py policies/policy.json             # apply (QoS off)
python3 apply_policy.py policies/policy.json --qos on    # apply with the priority queue for "queue": 1 rules
python3 apply_policy.py policies/policy.json --dry-run   # show the flows, change nothing
python3 verify.py                                        # tests, saved to results/
sudo ovs-ofctl -O OpenFlow13 dump-flows s1               # flow table evidence
git add -A && git commit -m "policy v1" && git tag policy-v1
./rollback.sh policy-v1                                  # restore a tagged version and verify
hostcmd mon1 tcpdump -n -i mon1-eth0 udp port 5005 -c 20 # monitor evidence
sudo ./qos_experiment.sh baseline                        # 3 times with --qos off, then 3 times "policy" with --qos on
python3 analyze.py --summary                             # all runs with ranges
```

## Flow priorities that apply_policy.py installs

| Priority | Match | Action |
|---|---|---|
| 350 | explicit deny rule from the JSON | drop |
| 300 | allow rule from the JSON, plus its reverse rule | NORMAL (telemetry with QoS on: queue 1, then the uplink) |
| 200 | same group, if `allow_intra_group` is true | NORMAL |
| 100 | any IPv4 traffic | drop (default deny) |
| 50 | any IPv4 traffic (policy-v0 only) | NORMAL |
| 10 | ARP | NORMAL (a documented limitation) |
| 0 | anything else | drop |

## Common problems

| Message or symptom | Fix |
|---|---|
| `Cannot reach the controller` | Start `./start_controller.sh` in terminal 1 first |
| `Expected switches 1 and 2 connected ... found []` | Start the controller before `topology.py`. Otherwise restart both and run `./reset.sh` between attempts |
| Every ping fails right after starting | No policy is applied yet (fail-secure). Apply `v0_allow_all.json` |
| `hostcmd: host 'eng1' not found` | The network is not running; start `sudo python3 topology.py` |
| `RTNETLINK answers: File exists` or other leftovers | `./reset.sh` and start again |
| Tests pass in one direction only | The reverse rule is missing in `translate_rule()` |
| `STOP: the supplied QOS-BULK rule ... is not installed` | Your policy or `translate_rule()` drops QOS-BULK |
| Ryu will not install or start | Use fallback mode (setup guide, Plan C) |

Educational prototype only. Work only inside the lab VM.
