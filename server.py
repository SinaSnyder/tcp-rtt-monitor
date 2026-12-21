#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TCP RTT Monitor - Server (Advanced Version)

Multi-threaded TCP server that:
  * Listens on a configured port.
  * Performs the HELLO/WELCOME handshake and issues a unique session_id per connection.
  * Handles HELLO / PING / STATS messages from many clients concurrently.
  * Simulates network conditions: random response delay (min..max ms) and response drop rate.
  * Sends PONG responses possibly out of request order (per-client concurrent processing).
  * Persists each client's final STATS into results.csv (thread-safe).
  * Handles sudden client disconnection and releases resources.

Protocol (every message is a single text line terminated by '\\n'):
  Client -> Server: HELLO <client_id>
  Server -> Client: WELCOME <client_id> <session_id>
  Client -> Server: PING <sequence_number> <attempt>
  Server -> Client: PONG <sequence_number> <attempt>
  Client -> Server: STATS <json>
  Server -> Client: STATS_OK <session_id>
  Server -> Client: ERROR <error_code>

Error codes (student-defined, documented in README.md):
  100 - Invalid message format
  101 - Message received before HELLO / unexpected message
  102 - Invalid JSON in STATS
  103 - Missing required fields in STATS
"""

import argparse
import csv
import json
import os
import random
import socket
import threading
import time
import uuid

CSV_FILE = "results.csv"

HEADER = [
    "client_id", "session_id", "total_pings", "successful_pings", "lost_pings",
    "total_attempts", "retransmissions", "packet_loss_rate", "valid_rtt_samples",
    "avg_rtt_ms", "min_rtt_ms", "max_rtt_ms", "jitter_ms",
    "estimated_rtt_ms", "dev_rtt_ms", "timeout_ms",
]

ERROR_CODES = {
    100: "Invalid message format",
    101: "Message received before HELLO / unexpected message",
    102: "Invalid JSON in STATS",
    103: "Missing required fields in STATS",
    104: "Invalid STATS values or session mismatch",
    105: "Duplicate STATS submission for session",
}

_csv_lock = threading.Lock()
_csv_header_written = False
_recorded_sessions = set()


def _ensure_csv_header():
    global _csv_header_written
    with _csv_lock:
        if _csv_header_written:
            return
        need_header = (not os.path.exists(CSV_FILE)) or os.path.getsize(CSV_FILE) == 0
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if need_header:
                writer.writerow(HEADER)
        _csv_header_written = True


def append_stats_row(session_id, row):
    """Append one STATS row once per session_id in a thread-safe manner."""
    _ensure_csv_header()
    with _csv_lock:
        if session_id in _recorded_sessions:
            return False
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(row)
        _recorded_sessions.add(session_id)
        return True


class ClientHandler(threading.Thread):
    def __init__(self, conn, addr, min_delay, max_delay, drop_rate):
        super().__init__(daemon=True)
        self.conn = conn
        self.addr = addr
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.drop_rate = drop_rate
        self.session_id = str(uuid.uuid4())
        self.client_id = None
        self.handshaked = False
        self.stats_submitted = False
        self._state_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._buffer = ""
        self._running = True

    def send(self, msg):
        with self._send_lock:
            with self._state_lock:
                if not self._running:
                    return
            try:
                self.conn.sendall((msg + "\n").encode("utf-8"))
            except OSError:
                with self._state_lock:
                    self._running = False

    def error(self, code):
        self.send(f"ERROR {code}")

    def handle_line(self, line):
        parts = line.split()
        if not parts:
            return
        cmd = parts[0]

        if cmd == "HELLO":
            if len(parts) < 2 or len(parts) > 2:
                self.error(100)
                return
            with self._state_lock:
                if self.handshaked:
                    self.error(101)
                    return
                self.client_id = parts[1]
                self.handshaked = True
            self.send(f"WELCOME {self.client_id} {self.session_id}")
            print(f"[SERVER] {self.addr} HELLO client_id={self.client_id} session={self.session_id}")
            return

        with self._state_lock:
            handshaked = self.handshaked
        if not handshaked:
            self.error(101)
            return

        if cmd == "PING":
            if len(parts) != 3:
                self.error(100)
                return
            try:
                seq = int(parts[1])
                attempt = int(parts[2])
            except ValueError:
                self.error(100)
                return
            if seq < 1 or attempt < 1:
                self.error(100)
                return
            threading.Thread(
                target=self._respond_ping, args=(seq, attempt), daemon=True
            ).start()
            return

        if cmd == "STATS":
            json_str = line[len("STATS"):].strip()
            self._handle_stats(json_str)
            return

        self.error(100)

    def _respond_ping(self, seq, attempt):
        delay = random.uniform(self.min_delay, self.max_delay) / 1000.0
        time.sleep(delay)
        with self._state_lock:
            if not self._running:
                return
        if random.random() < self.drop_rate:
            print(f"[SERVER] DROP PONG seq={seq} attempt={attempt} client={self.client_id}")
            return
        self.send(f"PONG {seq} {attempt}")

    def _handle_stats(self, json_str):
        try:
            data = json.loads(json_str)
        except (json.JSONDecodeError, ValueError):
            self.error(102)
            return

        if not isinstance(data, dict):
            self.error(102)
            return

        missing = [k for k in HEADER if k not in data]
        if missing:
            self.error(103)
            return

        if data.get("session_id") != self.session_id or data.get("client_id") != self.client_id:
            self.error(104)
            return

        try:
            total_pings = int(data["total_pings"])
            successful_pings = int(data["successful_pings"])
            lost_pings = int(data["lost_pings"])
            total_attempts = int(data["total_attempts"])
            retransmissions = int(data["retransmissions"])
            valid_samples = int(data["valid_rtt_samples"])
            plr = float(data["packet_loss_rate"])
            timeout_ms = float(data["timeout_ms"])
        except (TypeError, ValueError):
            self.error(104)
            return

        if (
            total_pings < 0 or successful_pings < 0 or lost_pings < 0
            or total_attempts < 0 or retransmissions < 0 or valid_samples < 0
            or plr < 0.0 or plr > 100.0 or timeout_ms < 0.0
            or successful_pings + lost_pings != total_pings
        ):
            self.error(104)
            return

        with self._state_lock:
            if self.stats_submitted:
                self.error(105)
                return
            self.stats_submitted = True

        row = ["" if data.get(k) is None else data.get(k) for k in HEADER]
        inserted = append_stats_row(self.session_id, row)
        if not inserted:
            self.error(105)
            return

        self.send(f"STATS_OK {self.session_id}")
        print(f"[SERVER] STATS saved client_id={self.client_id} session={self.session_id}")

    def run(self):
        try:
            while True:
                with self._state_lock:
                    if not self._running:
                        break
                try:
                    data = self.conn.recv(4096)
                except OSError:
                    break
                if not data:
                    break
                with self._state_lock:
                    self._buffer += data.decode("utf-8", errors="replace")
                while True:
                    with self._state_lock:
                        if "\n" not in self._buffer:
                            break
                        line, self._buffer = self._buffer.split("\n", 1)
                    line = line.strip()
                    if line:
                        try:
                            self.handle_line(line)
                        except Exception:
                            self.error(100)
                    with self._state_lock:
                        if not self._running:
                            break
        finally:
            with self._state_lock:
                self._running = False
            try:
                self.conn.close()
            except OSError:
                pass
            print(f"[SERVER] Connection closed {self.addr}")


def main():
    parser = argparse.ArgumentParser(description="TCP RTT Monitor Server")
    parser.add_argument("--port", type=int, required=True, help="Port to listen on")
    parser.add_argument("--min-delay", type=float, default=0.0,
                        help="Minimum artificial response delay (ms)")
    parser.add_argument("--max-delay", type=float, default=0.0,
                        help="Maximum artificial response delay (ms)")
    parser.add_argument("--drop-rate", type=float, default=0.0,
                        help="Probability of dropping a response (0..1)")
    args = parser.parse_args()

    if args.min_delay < 0 or args.max_delay < args.min_delay:
        raise ValueError("Invalid delay range: require 0 <= min-delay <= max-delay")
    if not (0.0 <= args.drop_rate <= 1.0):
        raise ValueError("Invalid drop-rate: require 0.0 <= drop-rate <= 1.0")

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", args.port))
    server.listen(50)
    print(f"[SERVER] Listening on port {args.port} "
          f"(min_delay={args.min_delay}ms, max_delay={args.max_delay}ms, drop_rate={args.drop_rate})")

    try:
        while True:
            conn, addr = server.accept()
            handler = ClientHandler(conn, addr, args.min_delay, args.max_delay, args.drop_rate)
            handler.start()
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down")
    finally:
        server.close()


if __name__ == "__main__":
    main()