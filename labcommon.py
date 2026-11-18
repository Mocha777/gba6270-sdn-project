"""Shared helpers for the GBA 6270 starter kit (complete; you do not need to change this file)."""
import ipaddress
import json
import os

KIT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(KIT_DIR, "lab_config.json")
SCHEMA_FILE = os.path.join(KIT_DIR, "policy_schema.json")
STATE_FILE = os.path.join(KIT_DIR, "logs", "lab_state.json")
RESULTS_DIR = os.path.join(KIT_DIR, "results")


def load_json(path):
    with open(path) as f:
        return json.load(f)


def load_config():
    return load_json(CONFIG_FILE)


def load_state():
    """Port names and numbers written by topology.py when the lab starts."""
    if not os.path.exists(STATE_FILE):
        raise SystemExit("Lab state not found. Start the lab first: sudo python3 topology.py")
    return load_json(STATE_FILE)


def group_cidr(config, group):
    return config["groups"][group]["cidr"]


def group_of_ip(config, ip):
    """Return the group whose address block contains ip, or None."""
    addr = ipaddress.ip_address(ip)
    for name, g in config["groups"].items():
        if addr in ipaddress.ip_network(g["cidr"]):
            return name
    return None


def host_of_ip(config, ip):
    for name, h in config["hosts"].items():
        if h.get("ip") == ip:
            return name
    return None


def cidr_to_ryu(cidr):
    """'10.0.20.0/24' -> '10.0.20.0/255.255.255.0' (address/mask format accepted by Ryu ofctl_rest)."""
    net = ipaddress.ip_network(cidr)
    if net.prefixlen == 32:
        return str(net.network_address)
    return "%s/%s" % (net.network_address, net.netmask)


def chown_to_user(path):
    """Files created with sudo are given back to the normal user, so Git keeps working."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid and os.path.exists(path):
        try:
            os.chown(path, int(uid), int(gid))
        except OSError:
            pass
