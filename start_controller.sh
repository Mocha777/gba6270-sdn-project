#!/bin/bash
# start_controller.sh (complete): start the Ryu SDN controller with its REST API.
# Keep this terminal open. Ryu listens on ALL network interfaces by default, so both the
# REST API (8080) and the OpenFlow port (6653) are bound to 127.0.0.1 (this VM only).
# Check from another terminal:  ss -ltnp | grep -E "8080|6653"
RYU=/opt/ryu-venv/bin/ryu-manager
if [ ! -x "$RYU" ]; then
  echo "Ryu is not installed ($RYU missing). Run ./install.sh, or use the fallback (see the Lab Setup Guide, Plan C)."
  exit 1
fi
exec "$RYU" --wsapi-host 127.0.0.1 --wsapi-port 8080 --ofp-listen-host 127.0.0.1 --ofp-tcp-listen-port 6653 \
     ryu.app.ofctl_rest "$@" 2>&1 | grep --line-buffered -v "SyntaxWarning\|assert interval is not 0"
