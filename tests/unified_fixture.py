"""Canonical managed-world fixture shared by the focused world API tests.

The fixture uses the real TrainingRoom, physical world, Management account
records, replay archive and world_api request path.  Its roster is intentionally
small so tests can exercise causal behavior without constructing every market
participant; full-roster behavior is covered by the room and HTTP suites.
"""
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import arena.server as server
from arena.config import load_rules_for_date
from arena.management import Management
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster
from arena.world_api import handle_request


class WorldAPITestCase(unittest.TestCase):
    accounts = {
        "admin": ("Host", "super_admin", "assigned"),
        "alice": ("Alice", "member", "assigned"),
        "bob": ("Bob", "member", "assigned"),
        "selfie": ("Self Selecting", "member", "self"),
        "outsider": ("Outsider", "member", "assigned"),
    }

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_globals = (server.MANAGEMENT, server.ROOM_DATA, server.ROOMS,
                            server.RESTORATIONS)
        server.MANAGEMENT = Management(self.root / "management.json")
        server.ROOM_DATA = self.root / "rooms"
        server.ROOMS = {}
        server.RESTORATIONS = {}
        self.manager = server.MANAGEMENT
        self.data = self.manager.read()
        for username, (name, role, mode) in self.accounts.items():
            self.manager.create_account(self.data, username, "test-password-123", name, role, mode)
        self.account = {name: self.data["accounts"][name] for name in self.accounts}
        self.admin = self.account["admin"]
        self.alice = self.account["alice"]
        self.bob = self.account["bob"]
        self.selfie = self.account["selfie"]
        self.outsider = self.account["outsider"]

    def tearDown(self):
        (server.MANAGEMENT, server.ROOM_DATA, server.ROOMS,
         server.RESTORATIONS) = self.old_globals
        self.temp.cleanup()

    @staticmethod
    def small_roster():
        original = {p.id: p for p in make_roster()}
        selected = [original[f"gen_{kind}_001"]
                    for kind in ("solar", "wind", "hydro", "thermal")]
        # Keep an industrial producer account and one VPP with a single
        # physical customer.  The customer remains a meter, not a second seat.
        factory = replace(original["load_cement_002"], kind="industrial",
                          side="buy", retailer_id=None, claimable=True)
        customer = replace(original["load_food_processing_010"],
                           kind="retail_customer", side="none",
                           retailer_id="vpp_001", claimable=False)
        vpp = replace(original["vpp_001"], client_ids=(customer.id,))
        return [asdict(row) for row in (*selected, factory, customer, vpp)]

    def create_room(self, *, seed=73, scenario="normal", clock=None,
                    npc_enabled=False, assignments=None):
        assignments = assignments or {"alice": "load_cement_002",
                                      "bob": "gen_hydro_001"}
        rid = f"unit{len(server.ROOMS):08d}"
        start = date(2026, 10, 28)
        room = TrainingRoom(
            load_rules_for_date(start), start, seed,
            token_hash(self.manager.room_token(self.data, rid, "admin")),
            token_hash("test-invite"),
            roster_saved=self.small_roster(),
            roster_settings={"generation_scale": 1, "industry_base_load_factor": .07},
            clock_options=clock,
            horizon_days=1,
            physical_options={"scenario": scenario, "npc_enabled": npc_enabled},
        )
        room.managed = True
        room.room_id = rid
        room.record_decisions = True
        for username, account in self.account.items():
            account["room_id"] = rid
            account["seat_id"] = None
        for username, seat_id in assignments.items():
            account = self.account[username]
            token = self.manager.room_token(self.data, rid, username)
            room.assign_seat(seat_id, account["name"], token_hash(token), "delayed")
            account["seat_id"] = seat_id
        # An unassigned account outside the room must not inherit lobby access.
        self.account["outsider"]["room_id"] = None
        self.data["room_id"] = rid
        self.manager.save(self.data)
        server.save_room(rid, room)
        server.ROOMS[rid] = room
        self.rid = rid
        self.room_path = ["api", "world", "rooms", rid]
        return rid, room

    def call(self, method, path=None, body=None, account=None, query=None):
        try:
            return handle_request(method, path or ["api", "world"], query or {},
                                  body or {}, account or self.admin)
        except PermissionError as error:
            return 403, {"error": str(error)}
        except FileNotFoundError as error:
            return 404, {"error": str(error)}
        except (RuntimeError, OSError) as error:
            return 503, {"error": str(error)}
        except (TypeError, ValueError, KeyError) as error:
            return 400, {"error": str(error)}

    def world(self, rid=None, action=None, body=None, account=None, view=None,
              method="GET", root=False, query=None):
        path = ["api", "world"] if root else ["api", "world", "rooms"]
        if rid and not root:
            path.append(rid)
        if action:
            path.append(action)
        query = dict(query or {})
        if view is not None:
            query["view"] = view
        if root and rid:
            query["room_id"] = rid
        return self.call(method, path, body, account, query)

    def action(self, rid, action, body=None, account=None, view=None):
        status, current = self.world(rid, account=account)
        if status != 200:
            return status, current
        payload = {"revision": current["room"]["revision"], **(body or {})}
        return self.world(rid, action, payload, account, view, method="POST")

    def start(self, rid=None):
        rid = rid or self.rid
        return self.action(rid, "start")

    def store(self):
        return server.ROOMS[self.rid]
