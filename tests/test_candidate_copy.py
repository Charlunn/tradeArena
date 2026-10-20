"""Candidate copy must retain deepcopy isolation, alias and cycle semantics."""
from copy import deepcopy
from arena import server
from tests.unified_fixture import WorldAPITestCase


class CandidateCopyTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.rid,self.room=self.create_room()
        self.assertEqual(self.start()[0],200)

    def test_ordinary_orders_events_and_physics_match_standard_copy(self):
        self.assertEqual(self.action(self.rid,'orders',{'side':'buy','hour':12,
            'quantity_mwh':.001,'price_yuan_per_mwh':80},self.alice,view='trade')[0],200)
        expected=deepcopy(self.room);actual=server._copy_room_candidate(self.room)
        self.assertEqual(actual.market.events,expected.market.events)
        self.assertEqual(actual.market.orders,expected.market.orders)
        self.assertEqual(actual.market.trades,expected.market.trades)
        self.assertEqual(actual.commands,expected.commands)
        self.assertEqual(list(actual.physical.rows),list(expected.physical.rows))
        self.assertEqual(actual.clock_cursor(),expected.clock_cursor())
        actual.market.events[-1]['test']='detached'
        self.assertNotIn('test',self.room.market.events[-1])

    def test_shared_records_and_list_aliases_remain_shared_only_in_candidate(self):
        event={'kind':'synthetic','value':1.}
        self.room.market.events.extend([event,event])
        self.room.event_alias=self.room.market.events
        self.room.record_alias=event
        clone=server._copy_room_candidate(self.room)
        self.assertIs(clone.event_alias,clone.market.events)
        self.assertIs(clone.record_alias,clone.market.events[-1])
        self.assertIs(clone.market.events[-1],clone.market.events[-2])
        self.assertIsNot(clone.record_alias,event)
        clone.record_alias['value']=2.
        self.assertEqual(event['value'],1.)
        clone.market.events.append({'another':True})
        self.assertEqual(len(clone.market.events),len(self.room.market.events)+1)

    def test_nested_cycles_unknown_mappings_and_room_backreferences_detach(self):
        class ExtendedDict(dict):pass
        item=ExtendedDict(value=[]);item.metadata=['original']
        event={'nested':item};event['self']=event;event['room']=self.room
        self.room.market.events.append(event)
        expected=deepcopy(self.room);clone=server._copy_room_candidate(self.room)
        observed=clone.market.events[-1]
        self.assertIs(observed['self'],observed)
        self.assertIs(observed['room'],clone)
        self.assertIsInstance(observed['nested'],ExtendedDict)
        observed['nested']['value'].append(1);observed['nested'].metadata.append('new')
        self.assertEqual(item['value'],[]);self.assertEqual(item.metadata,['original'])
        self.assertEqual(expected.market.events[-1]['nested']['value'],[])
