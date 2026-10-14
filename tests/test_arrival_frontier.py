from datetime import date
import unittest
from arena.npc_arrivals import ArrivalQueue


class TieFrontierTests(unittest.TestCase):
    def test_partial_frontier_preserves_later_equal_time_events(self):
        q = ArrivalQueue(42, date(2026, 10, 28))
        for n in range(50): q.push(100, f"event{n}", f"actor{n}", "attention")
        expected = sorted(q._heap)
        tie = "8" * 64
        early = []
        while (item := q.pop_due(100, tie)) is not None: early.append(item)
        self.assertEqual(early, [item for item in expected if item.tie < tie])
        q.seal(100, tie)
        self.assertGreater(q.next_time(), 99)
        later = []
        while (item := q.pop_due(100)) is not None: later.append(item)
        q.seal(100)
        self.assertEqual(early + later, expected)
        with self.assertRaises(ValueError): q.push(100, "new", "actor", "attention")

    def test_partial_frontier_rejects_backdating(self):
        q = ArrivalQueue(42, date(2026, 10, 28))
        q.seal(100, "8" * 64)
        q.seal(100, "8" * 64)  # another server-sequenced human in same slot
        with self.assertRaises(ValueError): q.seal(100, "7" * 64)
        with self.assertRaises(ValueError): q.push(99, "old", "actor", "attention")
        q.push(101, "future", "actor", "attention")
        with self.assertRaises(ValueError): q.seal(101)


if __name__ == "__main__": unittest.main()
