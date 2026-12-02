#!/usr/bin/env python3
"""validate_policy.py (SKELETON: complete the TODO checks): check a policy file BEFORE it reaches the network.

Usage:  python3 validate_policy.py policies/policy.json
Exit code 0 = valid, 1 = invalid (the errors are printed). apply_policy.py calls validate() too,
so an invalid policy can never be applied.
"""
import ipaddress
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from labcommon import SCHEMA_FILE, group_of_ip, host_of_ip, load_config, load_json  # noqa: E402


# ---------------------------------------------------------------- supplied (complete)
def check_schema(policy):
    """Structure check against policy_schema.json (field names, types, allowed values)."""
    schema = load_json(SCHEMA_FILE)
    try:
        import jsonschema
    except ImportError:
        return ["python3-jsonschema is not installed (sudo apt install python3-jsonschema)"]
    v = jsonschema.Draft7Validator(schema)
    errors = []
    for e in sorted(v.iter_errors(policy), key=lambda e: list(e.path)):
        where = "/".join(str(p) for p in e.path) or "(top level)"
        errors.append("schema: %s: %s" % (where, e.message))
    return errors


def endpoints(rule):
    """Return (source description, destination description) for messages."""
    return rule.get("src", rule.get("src_ip")), rule.get("dst", rule.get("dst_ip"))


# ---------------------------------------------------------------- team checks (TODO)
# Each check returns a list of error messages (an empty list means "no problem").
# Until you finish them, the validator accepts almost anything, so finish these first.

def check_groups(policy, config):
    """Every src/dst group name must be one of the five lab groups in config["groups"]."""
    errors = []
    valid_groups = set(config["groups"].keys())

    for rule in policy["rules"]:
        rule_id = rule.get("id", "(missing id)")

        for side in ("src", "dst"):
            if side in rule and rule[side] not in valid_groups:
                errors.append(
                    "rule %s: unknown group %r in %s"
                    % (rule_id, rule[side], side)
                )

    return errors


def check_addresses(policy, config):
    """src_ip/dst_ip must be valid IPv4 addresses of lab hosts."""
    errors = []

    for rule in policy["rules"]:
        rule_id = rule.get("id", "(missing id)")

        for side in ("src_ip", "dst_ip"):
            if side not in rule:
                continue

            ip_text = rule[side]

            try:
                ipaddress.IPv4Address(ip_text)
            except (ValueError, TypeError):
                errors.append(
                    "rule %s: invalid IPv4 address %r in %s"
                    % (rule_id, ip_text, side)
                )
                continue

            if host_of_ip(config, ip_text) is None:
                errors.append(
                    "rule %s: IP %s in %s is not a known lab host"
                    % (rule_id, ip_text, side)
                )

    return errors


def check_ports(policy):
    """tcp and udp rules need dst_port from 1 to 65535; icmp and any rules must not have one."""
    errors = []

    for rule in policy["rules"]:
        rule_id = rule.get("id", "(missing id)")
        protocol = rule.get("protocol")
        port = rule.get("dst_port")

        if protocol in ("tcp", "udp"):
            if port is None:
                errors.append(
                    "rule %s: %s requires dst_port"
                    % (rule_id, protocol)
                )
            elif (
                isinstance(port, bool)
                or not isinstance(port, int)
                or not 1 <= port <= 65535
            ):
                errors.append(
                    "rule %s: dst_port must be an integer from 1 to 65535"
                    % rule_id
                )

        elif protocol in ("icmp", "any") and "dst_port" in rule:
            errors.append(
                "rule %s: %s must not have dst_port"
                % (rule_id, protocol)
            )

    return errors


def check_duplicate_ids(policy):
    """Two rules must never share an id."""
    errors = []
    seen = set()

    for rule in policy["rules"]:
        rule_id = rule.get("id")

        if rule_id in seen:
            errors.append(
                "duplicate rule id %r" % rule_id
            )
        else:
            seen.add(rule_id)

    return errors


def check_qos_bulk(policy, config):
    """The supplied QOS-BULK rule must be present and exactly equal to the lab configuration."""
    errors = []
    expected = config.get("qos_bulk_rule")

    matches = [
        rule for rule in policy["rules"]
        if rule.get("id") == "QOS-BULK"
    ]

    if not matches:
        errors.append("required QOS-BULK rule is missing")
    elif expected is None or matches[0] != expected:
        errors.append(
            "QOS-BULK rule is missing or has been changed"
        )

    return errors


def covers(rule, side, group, config):
    """True if the rule side refers to the given group."""
    if side in rule:
        return rule[side] == group

    ip = rule.get(side + "_ip")
    return ip is not None and group_of_ip(config, ip) == group


def check_guest_to_management(policy, config):
    """Prevent Guest from reaching Management and restrict default allow to policy-v0."""
    errors = []

    if (
        policy.get("default_inter_group_action") == "allow"
        and policy.get("version") != "policy-v0"
    ):
        errors.append(
            "default_inter_group_action 'allow' is only permitted in policy-v0"
        )

    for rule in policy["rules"]:
        if rule.get("action") != "allow":
            continue

        rule_id = rule.get("id", "(missing id)")

        try:
            guest_to_management = (
                covers(rule, "src", "guest", config)
                and covers(rule, "dst", "management", config)
            )
        except (ValueError, TypeError):
            guest_to_management = False

        if guest_to_management:
            errors.append(
                "rule %s: Guest must not be allowed to reach Management"
                % rule_id
            )

    return errors

def check_conflicts(policy):
    """Security Control: Detect contradictory or duplicat traffic rules that
    match the exact same source, destination, protocol, and port with
    opposing actions"""
    errors = []
    seen_rules = {}

    for rule in policy["rules"]:
        rule_id = rule.get("id", "(missing_id)")
        src_ep, dst_ep = endpoints(rule)
        traffic_key = (src_ep, dst_ep, rule.get("protocol"), rule.get("dst_port"))
        action = rule.get("action")

        if traffic_key in seen_rules:
            prev_id, prev_action = seen_rules[traffic_key]
            if prev_action != action:
                errors.append(
                        "rule %s: conflicts with the rule %s (same traffic %s -> %s, proto=%s, port=%s, has both %r and %r)"
                        % (rule_id, prev_id, src_ep, dst_ep, rule.get("protocol"), rule.get("dst_port"), prev_action, action)
                        )
        else:
            seen_rules[traffic_key] = (rule_id, action)

    return errors
    
# ---------------------------------------------------------------- driver (supplied)
def validate(policy):
    config = load_config()
    errors = check_schema(policy)
    if errors:                       # structure is broken: the other checks would crash
        return errors
    errors += check_groups(policy, config)
    errors += check_addresses(policy, config)
    errors += check_ports(policy)
    errors += check_duplicate_ids(policy)
    errors += check_qos_bulk(policy, config)
    errors += check_guest_to_management(policy, config)
    errors += check_conflicts(policy)
    return errors


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python3 validate_policy.py <policy.json>")
    path = sys.argv[1]
    try:
        policy = load_json(path)
    except (OSError, ValueError) as e:
        print("INVALID: cannot read %s: %s" % (path, e))
        sys.exit(1)
    errors = validate(policy)
    if errors:
        print("INVALID: %s (%d problem%s)" % (path, len(errors), "" if len(errors) == 1 else "s"))
        for e in errors:
            print("  - " + e)
        sys.exit(1)
    print("VALID: %s (%s, %d rules)" % (path, policy["version"], len(policy["rules"])))


if __name__ == "__main__":
    main()
