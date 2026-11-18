#!/bin/bash
# reset.sh (complete): clean up after a crash or before a fresh start.
# Stops lab processes, removes Mininet leftovers, and clears flow rules. Does not touch your files.
[ "$(id -u)" -eq 0 ] || exec sudo "$0" "$@"
cd "$(dirname "$0")"
pkill -f iot_sensor.py 2>/dev/null; pkill -f collector.py 2>/dev/null; pkill -f port_listener.py 2>/dev/null
pkill -f "http.server 80" 2>/dev/null; pkill iperf3 2>/dev/null; pkill -f topology.py 2>/dev/null
sleep 1
for b in s1 s2; do ovs-ofctl -O OpenFlow13 del-flows $b 2>/dev/null; done
ovs-vsctl -- --all destroy qos -- --all destroy queue 2>/dev/null
mn -c >/dev/null 2>&1
rm -f logs/lab_state.json logs/applied_policy.json
echo "Reset done. Start again with: ./start_controller.sh (terminal 1) and sudo python3 topology.py (terminal 2)"
