"""Transaction-copy isolation regressions; UI acceptance is separate."""
import unittest
from copy import deepcopy
from datetime import date
from arena.core import Order, Trade

class RecordCopyTest(unittest.TestCase):
    def order(self):
        return Order(1,'synthetic','buy',date(2026,10,3),12,.08,60.,60.,1,date(2026,10,1))
    def test_order_alias_and_mutation_isolation(self):
        o=self.order(); source={'orders':{1:o},'index':[o]}; q=deepcopy(source)
        self.assertIs(q['orders'][1],q['index'][0]); self.assertIsNot(o,q['index'][0])
        q['index'][0].remaining_mwh=0.;q['index'][0].status='filled'
        self.assertEqual((o.remaining_mwh,o.status),(60.,'open'))
    def test_dynamic_nested_metadata_and_cycle(self):
        o=self.order();o.metadata={'list':[o]};q=deepcopy(o)
        self.assertIs(q.metadata['list'][0],q);self.assertIsNot(q.metadata,o.metadata)
        q.metadata['list'].append('new');self.assertEqual(len(o.metadata['list']),1)
    def test_dictionary_alias(self):
        o=self.order();q=deepcopy([o.__dict__,o]);self.assertIs(q[0],q[1].__dict__)
    def test_frozen_trade_and_container_independence(self):
        t=Trade(1,'buyer','seller',date(2026,10,3),12,60.,.08,1,2);original=[t];q=deepcopy(original)
        self.assertIs(q[0],t);q.clear();self.assertEqual(len(original),1)
    def test_future_mutable_trade_field_falls_back(self):
        t=Trade(1,'buyer','seller',date(2026,10,3),12,60.,.08,1,2)
        object.__setattr__(t,'metadata',{'items':[1]});q=deepcopy(t)
        self.assertIsNot(q,t);q.metadata['items'].append(2);self.assertEqual(t.metadata['items'],[1])
if __name__=='__main__':unittest.main()
