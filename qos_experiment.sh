#!/bin/bash
# qos_experiment.sh (complete): one 60-second congestion run.
#   sudo ./qos_experiment.sh baseline     (QoS intervention off: apply_policy.py ... --qos off)
#   sudo ./qos_experiment.sh policy       (QoS intervention on:  apply_policy.py ... --qos on)
# Run each three times with the SAME access policy. Results go to results/qos_<label>_<time>_*.
# What happens in one run:
#   1. checks that the supplied QOS-BULK rule is installed (stops if it is missing)
#   2. starts a fresh collector on 'collector' (UDP 5005)
#   3. iot1 and iot2 each send 10 readings per second for 60 s
#   4. at the same time eng1 sends bulk TCP traffic to app1 (iperf3, port 5201) to fill the 10 Mbps uplink
#   5. analyze.py summarizes the run and appends it to results/qos_summary.csv
set -e
cd "$(dirname "$0")"
[ "$(id -u)" -eq 0 ] || exec sudo "$0" "$@"
LABEL="$1"
DURATION="${DURATION:-60}"
TARGET_MS="${TARGET_MS:-100}"
RATE=10
if [ "$LABEL" != "baseline" ] && [ "$LABEL" != "policy" ]; then
  echo "usage: sudo ./qos_experiment.sh baseline|policy     (optional: TARGET_MS=100 DURATION=60)"; exit 2
fi
[ -f logs/lab_state.json ] || { echo "Lab is not running (sudo python3 topology.py)"; exit 1; }
[ -f logs/applied_policy.json ] || { echo "No policy applied yet"; exit 1; }
VERSION=$(python3 -c "import json;print(json.load(open('logs/applied_policy.json'))['version'])")
QOS=$(python3 -c "import json;print(json.load(open('logs/applied_policy.json'))['qos'])")
if [ "$VERSION" = "policy-v0" ]; then
  echo "STOP: policy-v0 (allow-all) is the connectivity check, not the QoS baseline. Apply your final access policy."; exit 1
fi
if [ "$LABEL" = "baseline" ] && [ "$QOS" = "on" ]; then echo "WARNING: QoS is ON but this is a baseline run. Re-apply with --qos off."; fi
if [ "$LABEL" = "policy" ] && [ "$QOS" = "off" ]; then echo "WARNING: QoS is OFF but this is a policy run. Re-apply with --qos on."; fi

# 1. QOS-BULK must be installed on s1
if ! ovs-ofctl -O OpenFlow13 dump-flows s1 | grep -q "nw_dst=10.0.50.20.*tp_dst=5201\|nw_dst=10.0.50.20.*tcp_dst=5201"; then
  echo "STOP: the supplied QOS-BULK rule (engineering -> 10.0.50.20 TCP 5201) is not installed on s1."; exit 1
fi

TS=$(date +%Y%m%d_%H%M%S)
PREFIX="results/qos_${LABEL}_${TS}"
mkdir -p results
echo "== QoS run '$LABEL' ($VERSION, QoS $QOS), ${DURATION}s, target ${TARGET_MS} ms -> ${PREFIX}_*"

# 2. fresh collector for this run
pkill -f collector.py 2>/dev/null || true
sleep 0.5
./hostcmd collector python3 collector.py --out "${PREFIX}_telemetry.csv" > /dev/null 2>&1 &
COL=$!
sleep 1

# 4. bulk load (started first so the uplink is already full)
./hostcmd eng1 iperf3 -c 10.0.50.20 -p 5201 -t $((DURATION + 2)) -J > "${PREFIX}_iperf.json" 2>/dev/null &
BULK=$!
sleep 2
# 3. telemetry from two sensors
./hostcmd iot1 python3 iot_sensor.py --id iot1 --rate $RATE --duration "$DURATION" --sent-file "${PREFIX}_sent_iot1.txt" > /dev/null &
S1=$!
./hostcmd iot2 python3 iot_sensor.py --id iot2 --rate $RATE --duration "$DURATION" --sent-file "${PREFIX}_sent_iot2.txt" > /dev/null &
S2=$!
wait $S1 $S2
sleep 2            # let late packets arrive
wait $BULK || true
kill $COL 2>/dev/null || true; pkill -f "collector.py --out ${PREFIX}" 2>/dev/null || true

# restart the always-on collector used for monitoring
./hostcmd collector sh -c "python3 collector.py --out logs/collector_live.csv > logs/collector.log 2>&1 &" || true

# 5. summary
python3 analyze.py "$PREFIX" --label "$LABEL" --policy "$VERSION" --qos "$QOS" --target-ms "$TARGET_MS"
if [ -n "$SUDO_UID" ]; then chown "$SUDO_UID:$SUDO_GID" ${PREFIX}_* results/qos_summary.csv 2>/dev/null || true; fi
