#!/bin/bash
# setup_check.sh (complete): environment self-test. Prints PASS/FAIL for each part.
# Save the output for your report appendix:   ./setup_check.sh | tee results/setup_check.txt
cd "$(dirname "$0")"
FAILS=0
pass(){ printf "PASS  %s\n" "$1"; }
fail(){ printf "FAIL  %s\n      -> %s\n" "$1" "$2"; FAILS=$((FAILS+1)); }
warn(){ printf "WARN  %s\n      -> %s\n" "$1" "$2"; }
echo "GBA 6270 starter kit setup check   $(date '+%Y-%m-%d %H:%M')   $(. /etc/os-release; echo $PRETTY_NAME), $(uname -m)"
for c in mn mnexec ovs-vsctl ovs-ofctl iperf3 nc tcpdump curl git; do
  command -v $c >/dev/null && pass "command $c" || fail "command $c" "run ./install.sh (or see Lab Setup Guide, Plan B)"
done
/usr/bin/python3 -c "import mininet.net" 2>/dev/null && pass "Python module mininet" || fail "Python module mininet" "sudo apt install mininet"
/usr/bin/python3 -c "import requests" 2>/dev/null && pass "Python module requests" || fail "Python module requests" "sudo apt install python3-requests"
/usr/bin/python3 -c "import jsonschema" 2>/dev/null && pass "Python module jsonschema" || fail "Python module jsonschema" "sudo apt install python3-jsonschema"
if [ -x /opt/ryu-venv/bin/ryu-manager ] && /opt/ryu-venv/bin/ryu-manager --version 2>&1 | grep -q "4.34"; then
  pass "Ryu controller 4.34 (/opt/ryu-venv)"
else
  fail "Ryu controller" "run ./install.sh again; if it still fails, use fallback mode (Lab Setup Guide, Plan C)"
fi
if sudo -n true 2>/dev/null || [ "$(id -u)" -eq 0 ]; then SUDO="sudo"; else SUDO="sudo"; echo "      (sudo may ask for your password)"; fi
$SUDO ovs-vsctl show >/dev/null 2>&1 && pass "Open vSwitch service running ($($SUDO ovs-vsctl --version | head -1 | awk '{print $NF}'))" \
  || fail "Open vSwitch service" "sudo systemctl enable --now openvswitch-switch"
if lsmod 2>/dev/null | grep -q '^openvswitch' || $SUDO modprobe openvswitch 2>/dev/null; then
  pass "Open vSwitch kernel module"
else
  warn "Open vSwitch kernel module missing" "start the lab with: sudo python3 topology.py --userspace (Lab Setup Guide, Plan D)"
fi
[ -x ./hostcmd ] && pass "hostcmd helper" || fail "hostcmd helper" "chmod +x hostcmd"
for f in topology.py policy_schema.json policies/v0_allow_all.json validate_policy.py apply_policy.py verify.py rollback.sh mirror_setup.sh qos_experiment.sh analyze.py; do
  [ -f "$f" ] || fail "kit file $f" "re-download the starter kit"
done
pass "kit files present"
python3 validate_policy.py policies/v0_allow_all.json >/dev/null 2>&1 && pass "v0_allow_all.json passes the validator" \
  || fail "validator on v0_allow_all.json" "python3 validate_policy.py policies/v0_allow_all.json"
git config user.name >/dev/null && pass "Git user name set" || warn "Git user name not set" "git config --global user.name \"Your Name\""
if ss -ltn 2>/dev/null | grep -q ':8080'; then
  ss -ltn | grep ':8080' | grep -q '127.0.0.1:8080' && pass "controller REST API bound to 127.0.0.1 only" \
    || fail "controller REST API exposed beyond this VM" "start it with ./start_controller.sh"
else
  echo "INFO  controller not running now (start it with ./start_controller.sh when you work)"
fi
echo
if [ $FAILS -eq 0 ]; then echo "RESULT: all checks PASS"; else echo "RESULT: $FAILS check(s) FAILED. See the Lab Setup Guide, Section 6."; fi
exit $FAILS
