#!/usr/bin/env python3
"""End-to-end smoke test: server in-process + concurrent clients."""
import os
import socket
import sys
import threading
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(PROJECT_ROOT)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import server as srvmod
import client as clmod

CSV_FILE = "results.csv"
with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
    f.write(",".join(srvmod.HEADER) + "\n")

srvmod._csv_header_written = False
srvmod._recorded_sessions.clear()

listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", 5124))
listener.listen(50)
stop = threading.Event()
handlers = []


def accept_loop():
    listener.settimeout(0.5)
    while not stop.is_set():
        try:
            conn, addr = listener.accept()
        except socket.timeout:
            continue
        h = srvmod.ClientHandler(conn, addr, 5.0, 50.0, 0.1)
        handlers.append(h)
        h.start()


t = threading.Thread(target=accept_loop, daemon=True)
t.start()
time.sleep(0.3)

results = []


def run_client(cid, window):
    try:
        c = clmod.Client(cid, 20, "127.0.0.1", 5124, window, 2)
        c.run()
        results.append((
            cid, "OK", c.session_id, c.successful_pings,
            c.lost_pings, c.retransmissions, len(c.valid_samples),
        ))
    except Exception as e:
        results.append((cid, "ERR", repr(e), 0, 0, 0, 0))


threads = [
    threading.Thread(target=run_client, args=("c1", 4)),
    threading.Thread(target=run_client, args=("c2", 1)),
]
for th in threads:
    th.start()
for th in threads:
    th.join(timeout=60)

stop.set()
for h in handlers:
    try:
        h.conn.close()
    except OSError:
        pass
listener.close()

print("CLIENT RESULTS:")
for r in results:
    print(r)

print("\nCSV contents:")
with open(CSV_FILE, encoding="utf-8") as f:
    print(f.read())

ok = all(r[1] == "OK" for r in results) and len(results) == 2
print("\nSMOKE TEST:", "PASS" if ok else "FAIL")
raise SystemExit(0 if ok else 1)