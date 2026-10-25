"""Cold admission must read history only when checking historical membership."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from arena import world_api
from arena.room import token_hash

RID = 'scalecold001'
TOKEN = 'synthetic-room-token'


class Restoring(Exception):
    pass


class ColdMetadataReads(unittest.TestCase):
    def server(self):
        return SimpleNamespace(ROOMS={}, ROOM_DATA=Path('/synthetic-unused'),
                               RoomRestoring=Restoring, request_room_restore=Mock(return_value={'phase': 'queued'}))

    def assigned(self, account):
        server = self.server()
        with patch.object(Path, 'exists', return_value=True), \
             patch.object(Path, 'read_text', side_effect=AssertionError('unused archive read')) as read:
            with self.assertRaises(Restoring):
                world_api.resolve(server, RID, account, {})
        read.assert_not_called()
        server.request_room_restore.assert_called_once_with(RID)

    def test_administrator_does_not_decode_unused_history(self):
        self.assigned({'role': 'admin', 'username': 'teacher'})

    def test_super_administrator_does_not_decode_unused_history(self):
        self.assigned({'role': 'super_admin', 'username': 'teacher'})

    def test_legacy_assignment_does_not_decode_unused_history(self):
        self.assigned({'role': 'member', 'username': 'member', 'room_id': RID})

    def test_room_assignments_do_not_decode_unused_history(self):
        self.assigned({'role': 'member', 'username': 'member', 'room_assignments': {RID: {'seat_id': 'load_cement_002'}}})

    def history(self, commands, allowed):
        server = self.server()
        account = {'role': 'member', 'username': 'member'}
        with patch.object(Path, 'exists', return_value=True), \
             patch.object(Path, 'read_text', return_value=json.dumps({'commands': commands})) as read, \
             patch.object(world_api.Management, 'room_token', return_value=TOKEN):
            with self.assertRaises(Restoring if allowed else PermissionError):
                world_api.resolve(server, RID, account, {})
        read.assert_called_once_with(encoding='utf-8')
        if allowed:
            server.request_room_restore.assert_called_once_with(RID)
        else:
            server.request_room_restore.assert_not_called()

    def test_unassigned_historical_member_still_checks_matching_token(self):
        self.history([{'type': 'join', 'token_digest': token_hash(TOKEN)}], True)

    def test_unassigned_member_without_history_is_denied_before_queue(self):
        self.history([], False)

    def test_other_historical_token_does_not_authorize_member(self):
        self.history([{'type': 'join', 'token_digest': token_hash('other')}], False)

    def test_non_join_command_does_not_authorize_member(self):
        self.history([{'type': 'start', 'token_digest': token_hash(TOKEN)}], False)

    def test_invalid_room_id_is_rejected_without_io_or_queue(self):
        server = self.server()
        with patch.object(Path, 'exists') as exists:
            with self.assertRaises(FileNotFoundError):
                world_api.resolve(server, '../invalid', {'role': 'admin'}, {})
        exists.assert_not_called()
        server.request_room_restore.assert_not_called()

    def test_missing_archive_is_rejected_without_decode_or_queue(self):
        server = self.server()
        with patch.object(Path, 'exists', return_value=False), patch.object(Path, 'read_text') as read:
            with self.assertRaises(FileNotFoundError):
                world_api.resolve(server, RID, {'role': 'admin'}, {})
        read.assert_not_called()
        server.request_room_restore.assert_not_called()

    def test_loaded_room_keeps_identity_check_and_does_not_read_archive(self):
        server = self.server()
        room = SimpleNamespace(seats={}, room_id=None, record_decisions=False)
        server.ROOMS[RID] = room
        with patch.object(world_api, 'identity', return_value=(TOKEN, None)) as identity, \
             patch.object(Path, 'read_text') as read:
            self.assertIs(world_api.resolve(server, RID, {'role': 'admin'}, {}), room)
        identity.assert_called_once()
        read.assert_not_called()
        server.request_room_restore.assert_not_called()
        self.assertEqual(room.room_id, RID)

    def test_loaded_room_identity_denial_is_not_bypassed(self):
        server = self.server()
        server.ROOMS[RID] = SimpleNamespace()
        with patch.object(world_api, 'identity', side_effect=PermissionError('not a member')):
            with self.assertRaises(PermissionError):
                world_api.resolve(server, RID, {'role': 'member'}, {})
        server.request_room_restore.assert_not_called()
