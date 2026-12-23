import os
import socket
import sys
import tempfile
import threading
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import server as srvmod


class TestServerProtocol(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_csv = srvmod.CSV_FILE
        self.orig_header_flag = srvmod._csv_header_written
        srvmod.CSV_FILE = os.path.join(self.tmpdir.name, "results.csv")
        srvmod._csv_header_written = False
        srvmod._recorded_sessions.clear()

        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(10)
        self.port = self.listener.getsockname()[1]
        self.stop = threading.Event()
        self.handlers = []

        def accept_loop():
            self.listener.settimeout(0.2)
            while not self.stop.is_set():
                try:
                    conn, addr = self.listener.accept()
                except (socket.timeout, OSError):
                    continue
                h = srvmod.ClientHandler(conn, addr, 0.0, 0.0, 0.0)
                self.handlers.append(h)
                h.start()

        self.t = threading.Thread(target=accept_loop, daemon=True)
        self.t.start()

    def tearDown(self):
        self.stop.set()
        for h in self.handlers:
            try:
                h.conn.close()
            except OSError:
                pass
        self.listener.close()
        self.t.join(timeout=2)
        srvmod.CSV_FILE = self.orig_csv
        srvmod._csv_header_written = self.orig_header_flag
        srvmod._recorded_sessions.clear()
        self.tmpdir.cleanup()

    def test_error_before_hello_and_invalid_json(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        s.sendall(b"PING 1 1\n")
        resp = s.recv(1024).decode("utf-8").strip()
        self.assertEqual(resp, "ERROR 101")

        # Partial + split HELLO framing
        s.sendall(b"HEL")
        s.sendall(b"LO clientA\n")
        welcome = s.recv(1024).decode("utf-8").strip()
        self.assertTrue(welcome.startswith("WELCOME clientA "))
        session_id = welcome.split()[2]

        # Invalid JSON in STATS
        s.sendall(b"STATS {bad json}\n")
        err_json = s.recv(1024).decode("utf-8").strip()
        self.assertEqual(err_json, "ERROR 102")

        # Valid STATS + duplicate STATS rejected
        payload = {
            "client_id": "clientA",
            "session_id": session_id,
            "total_pings": 20,
            "successful_pings": 20,
            "lost_pings": 0,
            "total_attempts": 20,
            "retransmissions": 0,
            "packet_loss_rate": 0.0,
            "valid_rtt_samples": 20,
            "avg_rtt_ms": 5.0,
            "min_rtt_ms": 2.0,
            "max_rtt_ms": 9.0,
            "jitter_ms": None,
            "estimated_rtt_ms": 5.0,
            "dev_rtt_ms": 2.5,
            "timeout_ms": 15.0,
        }
        s.sendall(("STATS " + json.dumps(payload) + "\n").encode("utf-8"))
        ok_resp = s.recv(1024).decode("utf-8").strip()
        self.assertEqual(ok_resp, f"STATS_OK {session_id}")

        s.sendall(("STATS " + json.dumps(payload) + "\n").encode("utf-8"))
        dup_resp = s.recv(1024).decode("utf-8").strip()
        self.assertEqual(dup_resp, "ERROR 105")
        s.close()


if __name__ == "__main__":
    unittest.main()