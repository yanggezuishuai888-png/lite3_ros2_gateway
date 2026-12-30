"""Timing and stereo matching tests. Standard library only."""
from types import SimpleNamespace as Data
import unittest

from monitor import Metrics, NS, PeerClock


def image(t):
    return Data(header=Data(stamp=Data(sec=t//NS, nanosec=t%NS)), data=b"12",
                width=2, height=1, step=2, encoding="mono8")


class PairTest(unittest.TestCase):
    def test_match_once_even_if_right_first(self):
        m = Metrics()
        for side, arrival, stamp in [(1, 100, 2), (0, 102, 2), (1, 103, 2),
                                     (0, 160, 3), (1, 175, 4), (1, 230, 3)]:
            m.add(side, arrival * 10**6, image(stamp))
        r = m.summary(0, NS, 'ROS')
        self.assertEqual((r['paired'], r['right']['duplicates'], r['right']['unpaired']), (2, 1, 1))
        self.assertEqual(r['pair_arrival_gap']['max_ms'], 128.)
        self.assertEqual(r['pair_arrival_gap']['over_100ms'], 1)

    def test_freeze_and_invalid_input(self):
        m = Metrics()
        for side in (0, 1):
            m.add(side, 1, image(0))
            m.add(side, 2, image(1))
        r = m.snapshot().summary(0, 2*NS, 'ROS')
        self.assertEqual(r['pair_hz'], 0.5)
        self.assertEqual(r['left']['invalid'], 1)
        self.assertIsNone(r['pair_arrival_gap']['p95_ms'])
        self.assertGreater(r['last_pair_age_ms'], 1999)

    def test_same_source_stamp_gap_different_arrival_gap(self):
        m = Metrics()
        for side in (0, 1):
            m.add(side, NS, image(1))
            m.add(side, NS+150_000_000, image(33_333_334))
        r = m.summary(0, 2*NS, 'MCAP')
        self.assertAlmostEqual(r['paired_source_hz'], 30, places=5)
        self.assertEqual(r['source_gap']['over_100ms'], 0)
        self.assertEqual(r['pair_arrival_gap']['over_100ms'], 1)


class ClockTest(unittest.TestCase):
    def status(self, **changes):
        values = dict(camera_timestamp_policy="source (preserves RGB-D pairing)",
                      clock_mapping_valid="true", source_time_valid="true",
                      peer_bound_ns="3000000", peer_offset_ns="1000000",
                      clock_holdover_ns=str(3*NS), clock_status_age_ns="0", probe_age_ns="0")
        values.update(changes)
        row = Data(name="/lite3/gateway", values=[Data(key=k, value=v) for k,v in values.items()])
        return Data(header=image(100*NS).header, status=[row])

    def test_later_eye_and_clock_sign(self):
        clock = PeerClock()
        clock.update(self.status(), NS, 100*NS)
        m = Metrics()
        for side, ms in enumerate((42, 58)):
            m.add(side, NS + ms*10**6, image(100*NS), 100*NS + ms*10**6, clock)
        r = m.snapshot().summary(NS, NS+60_000_000, "ROS")
        self.assertEqual(r["source_to_pair"]["median_ms"], 57.)
        self.assertEqual(r["source_to_pair"]["valid_pairs"], 1)
        self.assertIsNone(clock.estimate(3*NS, 102*NS, 101*NS)[0])
        self.assertIsNone(clock.estimate(NS, 100*NS, 100*NS)[0])
        self.assertIsNone(clock.estimate(NS, 101*NS, 100*NS)[0])

    def test_fail_closed(self):
        clock = PeerClock()
        for change in (dict(camera_timestamp_policy="receive"), dict(clock_mapping_valid="false"),
                       dict(source_time_valid="false"), dict(peer_bound_ns="5000001"),
                       dict(probe_age_ns=str(3*NS)), dict(peer_offset_ns="bad")):
            clock.update(self.status(**change), NS, 100*NS)
            self.assertIsNone(clock.estimate(NS,100*NS,99*NS)[0])


if __name__ == "__main__":
    unittest.main()
