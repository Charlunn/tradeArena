"""New-room protocol wiring; old archive/practice identity stays explicit."""
import unittest
from copy import deepcopy

from arena import server, world_api
import test_management_room_configuration as fixtures


class MarketActivityCreationTests(unittest.TestCase):
    setUp = fixtures.ManagementRoomConfigurationTests.setUp
    tearDown = fixtures.ManagementRoomConfigurationTests.tearDown
    request = fixtures.ManagementRoomConfigurationTests.request
    create = fixtures.ManagementRoomConfigurationTests.create

    def managed(self, **kwargs):
        status, payload = self.create(**kwargs)
        self.assertEqual(status, 201, payload)
        rid = payload['room']['id']
        return rid, server.ROOMS[rid]

    def test_fresh_baseline_marks_attention_and_overview(self):
        rid, room = self.managed()
        self.assertEqual(room.physical_options.get('npc_attention_protocol'), 'staggered-baseline-v1')
        self.assertNotIn('npc_execution_protocol', room.physical_options)
        status, overview = self.request('/api/manage/overview', token=self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(overview['room'].get('npc_attention_protocol'), 'staggered-baseline-v1')
        self.assertEqual(server.load_room(rid).physical_options, room.physical_options)

    def test_fresh_enterprise_marks_visible_execution_only(self):
        rid, room = self.managed(npc_mode='enterprise')
        self.assertEqual(room.physical_options.get('npc_execution_protocol'), 'visible-book-v1')
        self.assertNotIn('npc_attention_protocol', room.physical_options)
        self.assertEqual(server.load_room(rid).physical_options, room.physical_options)
        status, overview = self.request('/api/manage/overview', token=self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(overview['room'].get('npc_execution_protocol'), 'visible-book-v1')

    def test_disabled_baseline_has_no_new_policy(self):
        _, room = self.managed(physical_options={'npc_enabled': False})
        self.assertNotIn('npc_attention_protocol', room.physical_options)
        self.assertNotIn('npc_execution_protocol', room.physical_options)

    def test_world_enabled_marks_attention(self):
        status, payload = self.request('/api/world/rooms', {
            'delivery_day': '2026-10-31', 'scripted_opponent': True,
            'clock': {'mode': 'manual'}}, self.admin)
        self.assertEqual(status, 201, payload)
        room = next(iter(server.ROOMS.values()))
        self.assertEqual(room.physical_options.get('npc_attention_protocol'), 'staggered-baseline-v1')

    def test_world_disabled_has_no_new_policy(self):
        status, payload = self.request('/api/world/rooms', {
            'delivery_day': '2026-10-31', 'scripted_opponent': False,
            'clock': {'mode': 'manual'}}, self.admin)
        self.assertEqual(status, 201, payload)
        room = next(iter(server.ROOMS.values()))
        self.assertNotIn('npc_attention_protocol', room.physical_options)

    def test_unmanaged_legacy_creation_and_restore_stay_unmarked(self):
        status, payload = self.request('/api/rooms', {
            'start_day': '2026-10-29', 'horizon_days': 1, 'clock': {'mode': 'manual'}})
        self.assertEqual(status, 201, payload)
        room = server.ROOMS[payload['id']]
        self.assertNotIn('npc_attention_protocol', room.physical_options)
        self.assertNotIn('npc_execution_protocol', room.physical_options)
        self.assertEqual(server.load_room(payload['id']).physical_options, room.physical_options)

    def test_practice_copies_protocol_without_injecting_one_into_legacy(self):
        rid, original = self.managed()
        data = server.MANAGEMENT.read()
        account = data['accounts']['teacher']
        # Exercise construction identity only, not a pretend completed match.
        for marked in (False, True):
            with self.subTest(marked=marked):
                room = deepcopy(original)
                room.finished = True
                if marked:
                    room.physical_options['npc_attention_protocol'] = 'staggered-baseline-v1'
                else:
                    room.physical_options.pop('npc_attention_protocol', None)
                source_options = deepcopy(room.physical_options)
                _, clone = world_api.practice(server, rid, room, deepcopy(data), account)
                self.assertEqual(clone.physical_options, source_options)
                self.assertEqual(room.physical_options, source_options)


if __name__ == '__main__':
    unittest.main()
