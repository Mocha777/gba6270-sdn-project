#!/usr/bin/env python3
"""analyze.py (complete): summary statistics for the QoS experiment.

One run (qos_experiment.sh calls this for you):
    python3 analyze.py results/qos_baseline_20261120_101500 --label baseline --target-ms 100
All runs so far, grouped by label, with the range across runs:
    python3 analyze.py --summary

Per run it reports: telemetry mean, 95th-percentile and maximum one-way delay, jitter
(average change in delay between consecutive readings), loss rate, the share of readings
delivered within the target, and bulk (iperf3) throughput.
Note: all lab hosts share one clock, so one-way delay from sender and receiver timestamps is valid
here. Across real devices it needs clock synchronization.
"""
import argparse
import csv
import glob
import json
import os
import statistics
import sys

KIT = os.path.dirname(os.path.abspath(__file__))
SUMMARY = os.path.join(KIT, "results", "qos_summary.csv")
FIELDS = ["run", "label", "policy", "qos", "target_ms", "sent", "received", "loss_pct", "mean_ms",
          "p95_ms", "max_ms", "jitter_ms", "within_target_pct", "bulk_mbps"]


def percentile(values, p):
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def analyze(prefix, target_ms):
    rows = list(csv.DictReader(open(prefix + "_telemetry.csv")))
    sent = 0
    for f in glob.glob(prefix + "_sent_*.txt"):
        sent += int(open(f).read().strip().split(",")[1])
    if sent == 0:                                   # fallback: highest sequence number seen
        by = {}
        for r in rows:
            by[r["sensor_id"]] = max(by.get(r["sensor_id"], -1), int(r["seq"]))
        sent = sum(v + 1 for v in by.values())
    delays = [float(r["delay_ms"]) for r in rows]
    jit = []
    for sid in sorted({r["sensor_id"] for r in rows}):
        d = [float(r["delay_ms"]) for r in sorted((r for r in rows if r["sensor_id"] == sid), key=lambda r: int(r["seq"]))]
        jit += [abs(b - a) for a, b in zip(d, d[1:])]
    bulk = float("nan")
    try:
        j = json.load(open(prefix + "_iperf.json"))
        bulk = j["end"]["sum_received"]["bits_per_second"] / 1e6
    except (OSError, ValueError, KeyError):
        pass
    received = len(rows)
    return {
        "run": os.path.basename(prefix), "target_ms": target_ms, "sent": sent, "received": received,
        "loss_pct": round(100.0 * max(0, sent - received) / sent, 2) if sent else float("nan"),
        "mean_ms": round(statistics.mean(delays), 2) if delays else float("nan"),
        "p95_ms": round(percentile(delays, 95), 2),
        "max_ms": round(max(delays), 2) if delays else float("nan"),
        "jitter_ms": round(statistics.mean(jit), 2) if jit else float("nan"),
        "within_target_pct": round(100.0 * sum(d <= target_ms for d in delays) / sent, 2) if sent else float("nan"),
        "bulk_mbps": round(bulk, 2),
    }


def summary():
    if not os.path.exists(SUMMARY):
        sys.exit("No runs yet (results/qos_summary.csv not found).")
    rows = list(csv.DictReader(open(SUMMARY)))
    print("%-34s %-8s %-9s %6s %8s %8s %8s %9s %8s" % ("run", "label", "policy", "loss%", "mean_ms",
                                                    "p95_ms", "jitter", "in_tgt%", "bulk_Mb"))
    for r in rows:
        print("%-34s %-8s %-9s %6s %8s %8s %8s %9s %8s" % (r["run"], r["label"], r["policy"], r["loss_pct"],
              r["mean_ms"], r["p95_ms"], r["jitter_ms"], r["within_target_pct"], r["bulk_mbps"]))
    print()
    for label in ("baseline", "policy"):
        g = [r for r in rows if r["label"] == label]
        if not g:
            continue
        print("%s: %d run(s)" % (label, len(g)))
        for k in ("mean_ms", "p95_ms", "loss_pct", "within_target_pct", "bulk_mbps"):
            v = [float(r[k]) for r in g if r[k] not in ("", "nan")]
            if v:
                print("   %-18s average %8.2f   range %.2f to %.2f" % (k, statistics.mean(v), min(v), max(v)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix", nargs="?")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--label", default="")
    ap.add_argument("--policy", default="")
    ap.add_argument("--qos", default="")
    ap.add_argument("--target-ms", type=float, default=100.0)
    a = ap.parse_args()
    if a.summary:
        return summary()
    if not a.prefix:
        ap.error("give a run prefix or --summary")
    r = analyze(a.prefix, a.target_ms)
    r.update(label=a.label, policy=a.policy, qos=a.qos)
    new = not os.path.exists(SUMMARY)
    with open(SUMMARY, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(r)
    print("Run %s (%s, QoS %s)" % (r["run"], a.label, a.qos))
    print("  telemetry: sent %d, received %d, loss %.2f%%" % (r["sent"], r["received"], r["loss_pct"]))
    print("  delay: mean %.2f ms, p95 %.2f ms, max %.2f ms, jitter %.2f ms" % (r["mean_ms"], r["p95_ms"], r["max_ms"], r["jitter_ms"]))
    print("  within %.0f ms target: %.2f%% of readings sent" % (a.target_ms, r["within_target_pct"]))
    print("  bulk traffic throughput: %.2f Mbit/s" % r["bulk_mbps"])
    print("  appended to results/qos_summary.csv")


if __name__ == "__main__":
    main()
