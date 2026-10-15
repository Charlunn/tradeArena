"""A within-interval arrival is not a second organizer clock advance."""
from copy import deepcopy
import unittest
from arena.server import check_progress_cursor,ProgressCursorChanged
from arena.npc_arrivals import POINT
from tests.test_shared_physical import tiny_room

class ProgressArrivalFrontierTests(unittest.TestCase):
    def room(self):
        r=tiny_room(horizon_days=1)
        r.physical_options.update(npc_policy='enterprise-reconstruction-v1',npc_arrivals=True)
        r.start();r.advance_tick()
        return r

    def test_new_arrival_in_same_physical_interval_does_not_reject_host(self):
        r=self.room();expected=deepcopy(r.clock_cursor())
        r.advance_arrivals(POINT)
        self.assertEqual(expected['current_point'],r.current_point)
        self.assertLess(expected['arrival_microseconds'],r.npc_arrival_cursor)
        check_progress_cursor(r,{'expected_cursor':expected})
        r.advance_tick()
        with self.assertRaises(ProgressCursorChanged):check_progress_cursor(r,{'expected_cursor':expected})

    def test_future_arrival_cursor_still_rejected(self):
        r=self.room();expected=deepcopy(r.clock_cursor());expected['arrival_microseconds']+=1
        with self.assertRaises(ProgressCursorChanged):check_progress_cursor(r,{'expected_cursor':expected})

if __name__=='__main__':unittest.main()
