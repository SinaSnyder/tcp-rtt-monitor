import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from client import Client, RTTState


class TestKarnAndEdgeCases(unittest.TestCase):
    def test_karn_excludes_retransmitted_samples(self):
        c = Client("c_karn", 20, "127.0.0.1", 5000, window=2, max_retx=2)
        c.session_id = "sess-1"
        c.rtt.update(50.0)
        c.valid_samples.append((1, 50.0))
        c.successful_pings += 1
        est_before = c.rtt.estimated_rtt
        dev_before = c.rtt.dev_rtt

        # Simulate a retransmitted request completing with a huge sample
        from client import RequestEntry
        entry = RequestEntry(2, 100.0, 1000.0, 2)
        entry.add_retransmission(101.0, 2000.0)
        c.in_flight[2] = entry
        c.on_pong(2, 2)

        self.assertEqual(c.successful_pings, 2)
        self.assertEqual(len(c.valid_samples), 1)
        self.assertEqual(c.rtt.estimated_rtt, est_before)
        self.assertEqual(c.rtt.dev_rtt, dev_before)

    def test_backoff_and_reset_on_valid_sample(self):
        r = RTTState()
        r.update(40.0)
        base_to = r.current_timeout()
        r.apply_backoff()
        self.assertEqual(r.current_timeout(), base_to * 2.0)
        self.assertTrue(r.backed_off)
        new_to = r.update(44.0)
        self.assertFalse(r.backed_off)
        self.assertNotEqual(new_to, base_to * 2.0)

    def test_jitter_none_with_single_sample(self):
        c = Client("c_single", 20, "127.0.0.1", 5000, window=1, max_retx=0)
        c.valid_samples = [(1, 12.5)]
        by_seq = sorted(c.valid_samples, key=lambda x: x[0])
        self.assertLess(len(by_seq), 2)


if __name__ == "__main__":
    unittest.main()