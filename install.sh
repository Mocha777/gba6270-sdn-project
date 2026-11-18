#!/bin/bash
# install.sh (complete): installs everything the lab needs on Ubuntu 24.04 or 22.04 (Intel/AMD or ARM).
# Run once inside your lab VM, from the kit folder:   ./install.sh
# Safe to run again; it skips what is already installed. Takes 5-15 minutes.
set -e
cd "$(dirname "$0")"
LOG="$PWD/logs/install.log"; mkdir -p logs; : > "$LOG"
step(){ echo; echo "== $1"; }
. /etc/os-release
echo "Installing the GBA 6270 lab on $PRETTY_NAME ($(uname -m)). Log: logs/install.log"
case "$VERSION_ID" in 22.04|24.04) ;; *) echo "NOTE: tested on Ubuntu 24.04 and 22.04; you have $VERSION_ID. Continuing.";; esac

step "1/5 Ubuntu packages (Mininet, Open vSwitch, tools)"
sudo apt-get update >>"$LOG" 2>&1
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y mininet openvswitch-switch \
  iperf3 netcat-openbsd tcpdump curl git python3-requests python3-jsonschema >>"$LOG" 2>&1 \
  || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y mininet openvswitch-switch iperf3 netcat-openbsd \
       tcpdump curl git python3-requests python3-jsonschema >>"$LOG" 2>&1
sudo systemctl enable --now openvswitch-switch >>"$LOG" 2>&1 || true
echo "   done"

step "2/5 uv (installs the older Python that Ryu needs, without touching the system Python)"
if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh >>"$LOG" 2>&1
fi
UV=$(command -v uv || echo "$HOME/.local/bin/uv")
if [ ! -x "$UV" ]; then
  echo "   FAILED to download uv (no internet, or the network blocks https://astral.sh)."
  echo "   Check the internet in the VM (open a web page), then run ./install.sh again."
  echo "   If it keeps failing, see the Lab Setup Guide, Plan B step 2."; exit 1
fi
export UV_NATIVE_TLS=1   # use Ubuntu's certificate store (helps on campus networks)
echo "   $($UV --version)"

step "3/5 Ryu 4.34 controller in /opt/ryu-venv (Python 3.8, pinned versions)"
if [ -x /opt/ryu-venv/bin/ryu-manager ] && /opt/ryu-venv/bin/ryu-manager --version 2>&1 | grep -q 4.34; then
  echo "   already installed"
else
  sudo mkdir -p /opt/ryu-venv && sudo chown "$(id -u):$(id -g)" /opt/ryu-venv
  $UV venv --python 3.8 /opt/ryu-venv >>"$LOG" 2>&1
  $UV pip install --python /opt/ryu-venv/bin/python "setuptools==67.6.1" pbr wheel >>"$LOG" 2>&1
  $UV pip install --python /opt/ryu-venv/bin/python --no-build-isolation -r requirements-ryu.txt >>"$LOG" 2>&1
  /opt/ryu-venv/bin/ryu-manager --version 2>&1 | grep -q 4.34 && echo "   Ryu 4.34 installed" \
    || { echo "   Ryu install FAILED (see logs/install.log). You can still work in fallback mode: Lab Setup Guide, Plan C."; }
fi

step "4/5 hostcmd helper and permissions"
chmod +x *.sh *.py hostcmd
sudo ln -sf "$PWD/hostcmd" /usr/local/bin/hostcmd
echo "   hostcmd linked into /usr/local/bin"

step "5/5 Git repository for your policies"
if [ ! -d .git ]; then
  git init -q && git add -A && git -c user.name="${GIT_NAME:-student}" -c user.email="${GIT_EMAIL:-student@example.com}" commit -qm "Starter kit" && echo "   Git repository created"
else echo "   Git repository already exists"; fi
git config user.name >/dev/null || echo "   Set your name for commits: git config --global user.name \"Your Name\"; git config --global user.email you@school.edu"

echo; echo "== Install finished. Now run: ./setup_check.sh"
