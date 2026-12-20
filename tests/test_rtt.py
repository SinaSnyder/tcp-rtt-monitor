import os
import sys
import unittest

# Ensure project root (parent of tests/) is on the path so `client` is importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from client import RTTState, ALPHA, BETA


class TestRTTState(unittest.TestCase):
    def test_first_sample_initialization(self):
        r = RTTState()
        ti = r.update(100.0)
        self.assertEqual(r.estimated_rtt, 100.0)
        self.assertEqual(r.dev_rtt, 50.0)
        self.assertEqual(ti, 100.0 + 4 * 50.0)
        self.assertTrue(r.initialized)

    def test_subsequent_update_formula(self):
        r = RTTState()
        r.update(100.0)
        ti = r.update(200.0)
        # EstimatedRTT = 0.875*100 + 0.125*200 = 112.5
        self.assertAlmostEqual(r.estimated_rtt, 112.5)
        # DevRTT = 0.75*50 + 0.25*|200 - 112.5| = 37.5 + 21.875 = 59.375
        self.assertAlmostEqual(r.dev_rtt, 59.375)
        self.assertAlmostEqual(ti, r.estimated_rtt + 4 * r.dev_rtt)

    def test_initial_timeout(self):
        r = RTTState()
        self.assertEqual(r.current_timeout(), 1000.0)

    def test_alpha_beta_values(self):
        self.assertEqual(ALPHA, 0.125)
        self.assertEqual(BETA, 0.25)


if __name__ == "__main__":
    unittest.main()
