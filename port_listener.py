#!/usr/bin/env python3
"""Simple TCP listener used on app1 for the SSH port (22). It accepts a connection and sends a
banner, so access tests on port 22 behave like a real service. (Complete; no changes needed.)"""
import socket
import sys
import threading

port = int(sys.argv[1]) if len(sys.argv) > 1 else 22
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("0.0.0.0", port))
srv.listen(50)
print("listening on TCP %d" % port, flush=True)


def handle(conn, addr):
    try:
        conn.sendall(b"SSH-2.0-GBA6270-lab-listener\r\n")
    finally:
        conn.close()
    print("connection from %s" % addr[0], flush=True)


while True:
    c, a = srv.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()
