#!/usr/bin/env python3
"""Simulated IoT sensor (complete). Sends timestamped JSON readings over UDP.
Run it inside an IoT host, for example:
   hostcmd iot1 python3 iot_sensor.py --id iot1 --rate 10 --duration 60
Message format: {"sensor_id": "iot1", "seq": 0, "sent_ts": 1763000000.123456, "value": 21.7}
At the end it prints how many readings it sent (used by analyze.py to count losses)."""
import argparse
import json
import random
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--id", required=True)
ap.add_argument("--dst", default="10.0.50.10")
ap.add_argument("--port", type=int, default=5005)
ap.add_argument("--rate", type=float, default=10.0, help="messages per second")
ap.add_argument("--duration", type=float, default=60.0, help="seconds (0 = run until stopped)")
ap.add_argument("--sent-file", help="optional file to write the number of messages sent")
args = ap.parse_args()

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
interval = 1.0 / args.rate
start = time.time()
seq = 0
try:
    while args.duration <= 0 or time.time() - start < args.duration:
        msg = {"sensor_id": args.id, "seq": seq, "sent_ts": time.time(),
               "value": round(20 + random.random() * 5, 2)}
        try:
            sock.sendto(json.dumps(msg).encode(), (args.dst, args.port))
        except OSError:
            pass
        seq += 1
        next_t = start + seq * interval
        time.sleep(max(0.0, next_t - time.time()))
except KeyboardInterrupt:
    pass
print("%s sent %d messages" % (args.id, seq), flush=True)
if args.sent_file:
    with open(args.sent_file, "w") as f:
        f.write("%s,%d\n" % (args.id, seq))
