"""Ephemeral committed-state notifications, never an economic journal.

Only room revision numbers are shared. Clients must retrieve their own authorized
snapshot after connecting/reconnecting. No private bids, receipts or tokens enter
this hub. Slow readers coalesce revisions instead of accumulating event queues.
"""
from threading import Condition
from uuid import uuid4


class LiveEvents:
    def __init__(self):
        self.epoch = uuid4().hex
        self.condition = Condition()
        self.revisions = {}
        self.connections = {}

    def cursor(self, room_id):
        with self.condition:
            return f'{self.epoch}:{self.revisions.get(room_id, 0)}'

    def publish(self, room_id):
        with self.condition:
            self.revisions[room_id] = self.revisions.get(room_id, 0) + 1
            self.condition.notify_all()

    def wait(self, room_id, previous, timeout=5):
        with self.condition:
            self.condition.wait_for(lambda: self.cursor(room_id) != previous, timeout)
            return self.cursor(room_id)

    def acquire(self, room_id):
        with self.condition:
            if self.connections.get(room_id, 0) >= 128 or sum(self.connections.values()) >= 512:
                return False
            self.connections[room_id] = self.connections.get(room_id, 0) + 1
            return True

    def release(self, room_id):
        with self.condition:
            count = self.connections.get(room_id, 0) - 1
            if count > 0:
                self.connections[room_id] = count
            else:
                self.connections.pop(room_id, None)
