#!/bin/bash
# mirror_setup.sh (complete): copy every packet that passes switch s2 to the mon1 port.
# mon1 is the software traffic monitor (the NFV example). topology.py runs this automatically;
# you can run it again at any time:   sudo ./mirror_setup.sh            (port read from logs/lab_state.json)
#                                     sudo ./mirror_setup.sh s2-eth3    (port given by hand)
# Evidence:  hostcmd mon1 tcpdump -n -i mon1-eth0 udp port 5005 -c 20
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
PORT="$1"
if [ -z "$PORT" ]; then
  PORT=$(python3 -c "import json;print(json.load(open('$KIT/logs/lab_state.json'))['mon1_port'])")
fi
[ "$(id -u)" -eq 0 ] || exec sudo "$0" "$PORT"
ovs-vsctl clear bridge s2 mirrors >/dev/null 2>&1 || true
ovs-vsctl -- --id=@p get port "$PORT" \
          -- --id=@m create mirror name=mon select_all=true output-port=@p \
          -- set bridge s2 mirrors=@m >/dev/null
echo "Mirror 'mon' on s2: all traffic copied to $PORT (mon1)"
