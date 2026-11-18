#!/usr/bin/env python3
"""Telemetry collector (complete). Runs on host 'collector' (10.0.50.10) and listens on UDP 5005.
Every sensor message is JSON {"sensor_id", "seq", "sent_ts"}. The collector adds recv_ts and
writes one CSV row per message:  sensor_id,seq,sent_ts,recv_ts,delay_ms
topology.py starts it automatically (logs/collector_live.csv); qos_experiment.sh starts its own copy per run."""
import argparse
import csv
import json
import os
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=5005)
ap.add_argument("--out", required=True, help="CSV file to write")
args = ap.parse_args()

os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("0.0.0.0", args.port))
with open(args.out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["sensor_id", "seq", "sent_ts", "recv_ts", "delay_ms"])
    f.flush()
    while True:
        data, addr = sock.recvfrom(2048)
        recv_ts = time.time()
        try:
            m = json.loads(data.decode())
            w.writerow([m["sensor_id"], m["seq"], "%.6f" % m["sent_ts"], "%.6f" % recv_ts,
                        "%.3f" % ((recv_ts - m["sent_ts"]) * 1000.0)])
            f.flush()
        except (ValueError, KeyError):
            continue
