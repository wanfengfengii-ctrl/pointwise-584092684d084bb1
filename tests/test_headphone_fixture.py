import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from play.headphone import HeadphoneBench, HeadphonePort, PortUnavailable, ReplyLost, StaleCommand


def pcm(*samples):
    return struct.pack(f"<{len(samples)}h", *samples)


class HeadphoneFixtureTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / "desk.sqlite.headphone.sqlite"
        self.bench = HeadphoneBench(self.path, initial_played=100)
        self.port = HeadphonePort(self.path)

    def test_accepted_queue_can_sound_offline_and_power_cycle_discards_remainder(self):
        self.bench.lose_reply()
        with self.assertRaises(ReplyLost):
            self.port.enqueue(1, 100, pcm(11, 12, 13))
        self.assertEqual(self.port.read(), (1, 100, 103))
        self.assertEqual(self.bench.output(), [])
        self.bench.set_online(False)
        with self.assertRaises(PortUnavailable):
            self.port.read()
        self.assertEqual(self.bench.consume(1), 1)
        self.assertEqual(self.bench.power_cycle(), (2, 101, 101))
        self.bench.set_online(True)
        reopened = HeadphonePort(self.path)
        self.assertEqual(reopened.read(), (2, 101, 101))
        self.assertEqual(self.bench.consume(3), 0)
        self.assertEqual(self.bench.output(), [(1, 100, 11)])
        with self.assertRaises(StaleCommand):
            reopened.enqueue(1, 101, pcm(12))

    def test_a_delayed_send_uses_the_generation_and_tail_at_delivery(self):
        self.bench.delay_send()
        with self.assertRaises(ReplyLost):
            self.port.enqueue(1, 100, pcm(91))
        self.assertEqual(self.port.read(), (1, 100, 100))
        self.assertEqual(self.port.enqueue(1, 100, pcm(11)), (1, 100, 101))
        self.assertFalse(self.bench.deliver_delayed())
        self.bench.delay_send()
        with self.assertRaises(ReplyLost):
            self.port.enqueue(1, 101, pcm(92))
        self.assertEqual(self.bench.consume(1), 1)
        self.assertEqual(self.port.fence(1), (2, 101, 101))
        self.assertFalse(self.bench.deliver_delayed())
        self.assertEqual(self.bench.consume(2), 0)
        self.assertEqual(self.bench.output(), [(1, 100, 11)])

    def test_equal_final_observations_can_hide_different_generation_boundaries(self):
        histories = []
        for first_count in (2, 1):
            path = self.directory / f"history-{first_count}.sqlite"
            bench = HeadphoneBench(path, initial_played=100)
            port = HeadphonePort(path)
            port.enqueue(1, 100, pcm(11, 12, 13))
            bench.consume(first_count)
            bench.power_cycle()
            if first_count == 1:
                port.enqueue(2, 101, pcm(12, 13))
                bench.consume(1)
            bench.power_cycle()
            self.assertEqual(HeadphonePort(path).read(), (3, 102, 102))
            histories.append(bench.output())
        self.assertEqual(histories, [[(1, 100, 11), (1, 101, 12)], [(1, 100, 11), (2, 101, 12)]])
