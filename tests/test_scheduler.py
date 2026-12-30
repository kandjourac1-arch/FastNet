"""Contrôleur de concurrence, plan de segments et limiteur, sans réseau."""

import random
import unittest

from fastnet.download.controller import AdaptiveController
from fastnet.download.plan import SegmentPlan, gaps, merge
from fastnet.download.ratelimit import RateLimiter, parse_rate
from fastnet.download.transfer import load_state

MIB = 1024 * 1024


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def simulate(controller, clock, throughput, seconds, step=0.05):
    """Fait avancer le contrôleur avec un débit fonction du nombre de connexions."""
    for _ in range(int(seconds / step)):
        clock.now += step
        controller.on_bytes(int(throughput(controller.target) * step))
        controller.tick()


class ControllerTests(unittest.TestCase):
    def make(self, start=4, maximum=16, **options):
        clock = Clock()
        return AdaptiveController(start, maximum, clock=clock, **options), clock

    def test_grows_while_each_connection_adds_throughput(self):
        controller, clock = self.make(start=2)
        simulate(controller, clock, lambda n: n * MIB, 5)
        self.assertEqual(controller.target, 16)

    def test_stops_at_shared_ceiling(self):
        controller, clock = self.make()
        simulate(controller, clock, lambda n: 8 * MIB, 4)
        self.assertEqual(controller.target, 4)
        self.assertIn((4, "plafond"), controller.history)

    def test_finds_server_plateau(self):
        controller, clock = self.make(start=2)
        simulate(controller, clock, lambda n: min(n, 8) * MIB, 4)
        self.assertEqual(controller.target, 8)

    def test_refusal_during_a_probe_returns_to_the_previous_value(self):
        controller, clock = self.make()
        simulate(controller, clock, lambda n: n * MIB, 0.6)
        self.assertEqual(controller.target, 8)
        controller.on_congestion()
        self.assertEqual(controller.target, 4)

    def test_very_slow_line_is_not_probed_on_a_few_blocks(self):
        # 80 Ko/s partagés, reçus par blocs de 64 Kio à des instants irréguliers.
        for seed in range(20):
            controller, clock = self.make()
            controller.on_first_byte(1.2)
            noise = random.Random(seed)
            due = 0.0
            for _ in range(int(20 / 0.05)):
                clock.now += 0.05
                due += 80_000 * 0.05 * noise.uniform(0, 2)
                if due >= 65536:
                    due -= 65536
                    controller.on_bytes(65536)
                controller.tick()
            self.assertLessEqual(max(target for target, _ in controller.history), 8, seed)
            self.assertLessEqual(len(controller.history), 3, seed)

    def test_does_not_oscillate_on_noisy_plateau(self):
        for seed in range(20):
            controller, clock = self.make()
            noise = random.Random(seed)
            simulate(controller, clock, lambda n, r=noise: 8 * MIB * r.uniform(0.8, 1.2), 120)
            self.assertLessEqual(len(controller.history), 13, seed)
            self.assertLessEqual(controller.target, 5, seed)

    def test_congestion_halves_once_per_burst(self):
        controller, clock = self.make(start=16)
        clock.now = 10
        for _ in range(8):
            controller.on_congestion()
        self.assertEqual(controller.target, 8)
        clock.now += 5
        controller.on_congestion(retry_after=3)
        self.assertEqual(controller.target, 4)
        self.assertAlmostEqual(controller.pause_remaining(), 3)

    def test_recovery_is_additive_and_bounded(self):
        controller, clock = self.make(start=8, maximum=8, explore=False)
        controller.on_congestion()
        simulate(controller, clock, lambda n: n * MIB, 30)
        self.assertEqual([n for n, _ in controller.history], [8, 4, 5, 6, 7, 8])

    def test_never_below_one(self):
        controller, clock = self.make(start=1)
        for _ in range(5):
            clock.now += 10
            controller.on_congestion()
        self.assertEqual(controller.target, 1)
        with self.assertRaises(ValueError):
            AdaptiveController(5, 4)


class PlanTests(unittest.TestCase):
    def test_merge_and_gaps(self):
        self.assertEqual(merge([(5, 8), (0, 3), (3, 4), (6, 9), (2, 2)]), [(0, 4), (5, 9)])
        self.assertEqual(gaps(10, [(2, 4), (8, 10)]), [(0, 2), (4, 8)])
        self.assertEqual(gaps(10, []), [(0, 10)])

    def test_random_schedule_covers_every_byte_exactly_once(self):
        for seed in range(30):
            rng = random.Random(seed)
            size = rng.randrange(1, 40 * MIB)
            plan = SegmentPlan(size, 256 * 1024)
            covered, active = [], []
            while not plan.finished:
                if len(active) < 6:
                    segment = plan.take(rng.randrange(8 * MIB), 6)
                    if segment:
                        active.append(segment)
                segment = rng.choice(active)
                amount = plan.reserve(segment, rng.randrange(1, MIB))
                if amount:
                    covered.append((segment.pos, segment.pos + amount))
                    plan.commit(segment, amount)
                if segment.pos >= segment.end or rng.random() < 0.02:
                    plan.release(segment)
                    active.remove(segment)
            self.assertEqual(sum(b - a for a, b in covered), size, seed)
            self.assertEqual(merge(covered), [(0, size)], seed)

    def test_idle_worker_takes_half_of_the_slowest(self):
        plan = SegmentPlan(8 * MIB, 8 * MIB)
        slow = plan.take(8 * MIB, 1)
        stolen = plan.take(8 * MIB, 1)
        self.assertEqual((slow.end, stolen.start, stolen.end), (4 * MIB, 4 * MIB, 8 * MIB))
        self.assertEqual(plan.steals, 1)
        self.assertIsNone(SegmentPlan(0, 1).take(1, 1))

    def test_first_round_is_shared_equally(self):
        plan = SegmentPlan(8 * MIB, 256 * 1024)
        segments = [plan.take(None, 8) for _ in range(8)]
        self.assertEqual([s.end - s.start for s in segments], [MIB] * 8)

    def test_small_tail_is_not_stolen(self):
        plan = SegmentPlan(MIB - 1, MIB)
        plan.take(MIB, 1)
        self.assertIsNone(plan.take(MIB, 1))


class StateTests(unittest.TestCase):
    def test_v1_state_is_migrated(self):
        meta = {"chunk_size": 100, "chunks": 3}
        self.assertEqual(load_state({"version": 1, "progress": [100, 40, 50]}, meta, 250), [(0, 140), (200, 250)])

    def test_doubtful_state_is_ignored(self):
        meta = {"chunk_size": 100, "chunks": 3}
        for state in (
            None,
            [],
            {"version": 9},
            {"version": 1, "progress": [100, 40, 51]},
            {"version": 1, "progress": [True, 0, 0]},
            {"version": 2, "done": [[0, 251]]},
            {"version": 2, "done": [[5, 5]]},
            {"version": 2, "done": [["0", 5]]},
        ):
            self.assertEqual(load_state(state, meta, 250), [], state)


class RateLimiterTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_rate("500K"), 512000)
        self.assertEqual(parse_rate("1,5M/s"), 1.5 * MIB)
        for bad in ("", "0", "-1", "10", "2T", "abc"):
            with self.assertRaises(ValueError):
                parse_rate(bad)

    def test_average_rate(self):
        clock = Clock()

        def sleep(seconds):
            clock.now += seconds

        limiter = RateLimiter(1000, clock=clock, sleep=sleep)
        for _ in range(100):
            limiter.consume(100)
        self.assertAlmostEqual(clock.now, 10, delta=0.2)


if __name__ == "__main__":
    unittest.main()
