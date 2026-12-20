#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TCP RTT Monitor - Client (Advanced Version)

TCP client that:
  * Performs the HELLO/WELCOME handshake and obtains a session_id.
  * Sends N PING requests (N >= 20) using Window-Based Transmission: up to
    `window` requests may be outstanding (unacknowledged) at any time.
  * Records the send time of every transmission and matches incoming PONGs by
    (sequence_number, attempt); responses may arrive out of order.
  * Measures SampleRTT and updates EstimatedRTT / DevRTT / TimeoutInterval
    exactly per the class formulas (alpha=0.125, beta=0.25,
    TimeoutInterval = EstimatedRTT + 4*DevRTT).
  * Implements Karn's algorithm: SampleRTT of retransmitted requests is NOT
    used to update EstimatedRTT/DevRTT nor counted as a valid RTT sample.
  * Retransmits on timeout with exponential backoff (TimeoutInterval x2 per
    retransmission of the same request), up to --max-retx attempts.
  * Detects late/duplicate responses and prevents double counting of a request.
  * After all requests finish, sends STATS (single-line JSON) and waits for
    STATS_OK, then closes the connection.

Protocol (every message is a single text line terminated by '\\n'):
  Client -> Server: HELLO <client_id>
  Server -> Client: WELCOME <client_id> <session_id>
  Client -> Server: PING <sequence_number> <attempt>
  Server -> Client: PONG <sequence_number> <attempt>
  Client -> Server: STATS <json>
  Server -> Client: STATS_OK <session_id>
"""

import argparse
import json
import socket
import sys
import threading
import time

ALPHA = 0.125
BETA = 0.25
INITIAL_TIMEOUT_MS = 1000.0
MIN_PINGS = 20


class Attempt:
    __slots__ = ("number", "send_time")

    def __init__(self, number, send_time):
        self.number = number
        self.send_time = send_time


class RequestEntry:
    """Tracks one logical PING request (sequence_number) across its attempts."""

    __slots__ = (
        "seq", "attempts", "latest_attempt", "retries_done",
        "timeout_interval", "max_retx", "completed", "successful", "rtt",
    )

    def __init__(self, seq, send_time, timeout_interval, max_retx):
        self.seq = seq
        # attempt number -> Attempt
        self.attempts = {1: Attempt(1, send_time)}
        self.latest_attempt = 1
        self.retries_done = 0
        self.timeout_interval = timeout_interval
        self.max_retx = max_retx
        self.completed = False
        self.successful = False
        self.rtt = None

    def current_send_time(self):
        return self.attempts[self.latest_attempt].send_time

    def add_retransmission(self, send_time, timeout_interval):
        self.latest_attempt += 1
        self.retries_done += 1
        self.attempts[self.latest_attempt] = Attempt(self.latest_attempt, send_time)
        self.timeout_interval = timeout_interval


class RTTState:
    """EstimatedRTT / DevRTT / TimeoutInterval estimator (class formulas)."""

    def __init__(self):
        self.estimated_rtt = None
        self.dev_rtt = None
        self.timeout_interval = INITIAL_TIMEOUT_MS
        self.initialized = False

    def update(self, sample_rtt_ms):
        """Update with a valid (non-retransmitted, per Karn) SampleRTT."""
        if not self.initialized:
            self.estimated_rtt = sample_rtt_ms
            self.dev_rtt = sample_rtt_ms / 2.0
            self.initialized = True
        else:
            self.estimated_rtt = (
                (1 - ALPHA) * self.estimated_rtt + ALPHA * sample_rtt_ms
            )
            self.dev_rtt = (
                (1 - BETA) * self.dev_rtt
                + BETA * abs(sample_rtt_ms - self.estimated_rtt)
            )
        self.timeout_interval = self.estimated_rtt + 4 * self.dev_rtt
        return self.timeout_interval

    def current_timeout(self):
        return self.timeout_interval


class Client:
    def __init__(self, client_id, total_pings, host, port, window, max_retx):
        self.client_id = client_id
        self.total_pings = max(int(total_pings), MIN_PINGS)
        self.host = host
        self.port = int(port)
        self.window = max(1, int(window))
        self.max_retx = max(0, int(max_retx))
        self.session_id = None
        self.sock = None

        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._buffer = ""
        self._running = True
        self.stats_ok = threading.Event()

        self.in_flight = {}          # seq -> RequestEntry (outstanding requests)
        self.next_seq = 1            # next logical request to send
        self.done_sending = False

        self.rtt = RTTState()
        self.valid_samples = []      # (seq, rtt_ms) per Karn (first-attempt successes)
        self.successful_pings = 0
        self.lost_pings = 0
        self.total_attempts = 0      # every transmission (original + retransmissions)
        self.retransmissions = 0     # retransmission events

    # ---- connection / handshake ----
    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=10)
        self.sock.settimeout(None)
        self.send(f"HELLO {self.client_id}\n")
        self._perform_handshake()

    def send(self, data):
        self.sock.sendall(data.encode("utf-8"))

    def _read_line(self):
        while "\n" not in self._buffer:
            data = self.sock.recv(4096)
            if not data:
                return None
            self._buffer += data.decode("utf-8", errors="replace")
        line, self._buffer = self._buffer.split("\n", 1)
        return line.strip()

    def _perform_handshake(self):
        line = self._read_line()
        if not line or not line.startswith("WELCOME"):
            raise RuntimeError(f"Handshake failed: {line!r}")
        parts = line.split()
        # WELCOME <client_id> <session_id>
        self.session_id = parts[2] if len(parts) >= 3 else None
        print(f"[Client {self.client_id}] Connected. Session {self.session_id}")

    # ---- receiver thread ----
    def receiver_loop(self):
        try:
            while self._running:
                line = self._read_line()
                if line is None:
                    break
                self.handle_line(line)
        except (OSError, Exception):
            pass
        finally:
            with self._cv:
                self._running = False
                self._cv.notify_all()

    def handle_line(self, line):
        parts = line.split()
        if not parts:
            return
        cmd = parts[0]
        if cmd == "PONG" and len(parts) >= 3:
            try:
                seq = int(parts[1])
                attempt = int(parts[2])
            except ValueError:
                return
            self.on_pong(seq, attempt)
        elif cmd == "STATS_OK":
            self.stats_ok.set()
        elif cmd == "ERROR":
            print(f"[Client {self.client_id}] Server ERROR: {line}")

    def on_pong(self, seq, attempt):
        now = time.time()
        with self._cv:
            entry = self.in_flight.get(seq)
            if entry is None or entry.completed:
                # Duplicate or late response after final failure -> ignore
                return
            att = entry.attempts.get(attempt)
            if att is None:
                # Response to an unknown/old attempt -> ignore
                return

            rtt_ms = (now - att.send_time) * 1000.0
            entry.completed = True
            entry.successful = True
            entry.rtt = rtt_ms

            self.successful_pings += 1
            # Karn's algorithm: only first-attempt successes are valid RTT samples
            if entry.retries_done == 0:
                self.rtt.update(rtt_ms)
                self.valid_samples.append((seq, rtt_ms))

            print(
                f"[RTT] seq={seq} attempt={attempt} SampleRTT={rtt_ms:.2f}ms "
                f"EstimatedRTT={self.rtt.estimated_rtt:.2f}ms "
                f"DevRTT={self.rtt.dev_rtt:.2f}ms "
                f"TimeoutInterval={self.rtt.timeout_interval:.2f}ms"
            )
            self._print_pending()
            self.in_flight.pop(seq, None)
            self._cv.notify_all()

    def _print_pending(self):
        print(f"  Pending ACK: {len(self.in_flight)} request(s)")

    # ---- sender (window-based) ----
    def _sender_loop(self):
        while True:
            with self._cv:
                # Transmit new requests while the window allows
                while (
                    self.next_seq <= self.total_pings
                    and len(self.in_flight) < self.window
                ):
                    ti = self.rtt.current_timeout()
                    send_time = time.time()
                    entry = RequestEntry(self.next_seq, send_time, ti, self.max_retx)
                    self.in_flight[self.next_seq] = entry
                    self.total_attempts += 1
                    self.send(f"PING {self.next_seq} 1\n")
                    print(
                        f"[TX] PING {self.next_seq} attempt=1 "
                        f"timeout={ti:.2f}ms (outstanding={len(self.in_flight)})"
                    )
                    self.next_seq += 1

                if not self.in_flight:
                    if self.next_seq > self.total_pings:
                        break  # everything finished
                    self._cv.wait(0.1)
                    continue

                # Wait until the next response or the earliest timeout
                now = time.time()
                earliest = min(
                    e.current_send_time() + e.timeout_interval / 1000.0
                    for e in self.in_flight.values()
                )
                wait_for = max(0.0, earliest - now)
                self._cv.wait(wait_for)
                now = time.time()

                # Process timeouts of the latest attempt of each outstanding request
                for seq in list(self.in_flight.keys()):
                    entry = self.in_flight.get(seq)
                    if entry is None or entry.completed:
                        continue
                    if now >= entry.current_send_time() + entry.timeout_interval / 1000.0:
                        if entry.retries_done < entry.max_retx:
                            # Retransmit: new attempt, doubled timeout (exponential backoff)
                            entry.add_retransmission(
                                time.time(), entry.timeout_interval * 2.0
                            )
                            self.total_attempts += 1
                            self.retransmissions += 1
                            self.send(f"PING {seq} {entry.latest_attempt}\n")
                            print(
                                f"[RETX] PING {seq} attempt={entry.latest_attempt} "
                                f"timeout={entry.timeout_interval:.2f}ms"
                            )
                        else:
                            # All attempts exhausted -> request lost
                            entry.completed = True
                            entry.successful = False
                            self.lost_pings += 1
                            print(
                                f"[LOST] PING {seq} failed after "
                                f"{entry.max_retx} retransmission(s)"
                            )
                            self.in_flight.pop(seq, None)
                            self._cv.notify_all()

    # ---- final statistics ----
    def _send_stats(self):
        total = self.total_pings
        successful = self.successful_pings
        lost = self.lost_pings
        total_attempts = self.total_attempts
        retransmissions = self.retransmissions
        plr = (lost / total * 100.0) if total else 0.0

        valid = self.valid_samples
        vcount = len(valid)
        if vcount:
            rtts = sorted(r for _, r in valid)
            avg = sum(rtts) / vcount
            mn = min(rtts)
            mx = max(rtts)
            by_seq = sorted(valid, key=lambda x: x[0])
            if len(by_seq) >= 2:
                diffs = [
                    abs(by_seq[i][1] - by_seq[i - 1][1])
                    for i in range(1, len(by_seq))
                ]
                jitter = sum(diffs) / len(diffs)
            else:
                jitter = None
        else:
            avg = mn = mx = jitter = None

        stats = {
            "client_id": self.client_id,
            "session_id": self.session_id,
            "total_pings": total,
            "successful_pings": successful,
            "lost_pings": lost,
            "total_attempts": total_attempts,
            "retransmissions": retransmissions,
            "packet_loss_rate": round(plr, 4),
            "valid_rtt_samples": vcount,
            "avg_rtt_ms": round(avg, 4) if avg is not None else None,
            "min_rtt_ms": round(mn, 4) if mn is not None else None,
            "max_rtt_ms": round(mx, 4) if mx is not None else None,
            "jitter_ms": round(jitter, 4) if jitter is not None else None,
            "estimated_rtt_ms": (
                round(self.rtt.estimated_rtt, 4)
                if self.rtt.estimated_rtt is not None
                else None
            ),
            "dev_rtt_ms": (
                round(self.rtt.dev_rtt, 4) if self.rtt.dev_rtt is not None else None
            ),
            "timeout_ms": round(self.rtt.timeout_interval, 4),
        }

        line = "STATS " + json.dumps(stats) + "\n"
        print(f"[STATS] {json.dumps(stats)}")
        self.stats_ok.clear()
        self.send(line)
        self.stats_ok.wait(timeout=5)

    def run(self):
        self.connect()
        recv_thread = threading.Thread(target=self.receiver_loop, daemon=True)
        recv_thread.start()
        try:
            self._sender_loop()
        finally:
            self._send_stats()
            self._running = False
            try:
                self.sock.close()
            except OSError:
                pass
        recv_thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description="TCP RTT Monitor Client")
    parser.add_argument("client_id", help="Client identifier (no spaces)")
    parser.add_argument("total_pings", type=int, help="Number of PING requests (min 20)")
    parser.add_argument("--host", default="127.0.0.1", help="Server host")
    parser.add_argument("--port", type=int, default=5000, help="Server port")
    parser.add_argument("--window", type=int, default=4, help="Window size")
    parser.add_argument(
        "--max-retx", type=int, default=3, help="Max retransmissions per request"
    )
    args = parser.parse_args()
    client = Client(
        args.client_id, args.total_pings, args.host, args.port,
        args.window, args.max_retx,
    )
    client.run()


if __name__ == "__main__":
    main()
