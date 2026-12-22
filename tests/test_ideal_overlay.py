"""Second-floor visible map replay. No access to an active game."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import memory_map
import memory_run
import movement_rules
import planner
import server


def raw():
    return json.loads(Path(__file__).with_name('memory_domain.json').read_bytes())


def replay_state():
    m = memory_map.map_candidate(raw(),16)
    for node in m['nodes']:
        if node['typeVerified']:
            node.update(confirmed=True, knowledgeReason='confirmed', typeStatus='confirmed')
    for edge in m['edges']:
        edge.update(cells=1, observed=True, cellsKnown=True, cellsStatus='confirmed', structureStatus='confirmed')
    items = [dict(id=f'rogue_6_scrap_M_{i:02}', name=name, uses=count, charges=[count],
                  autoRule=True, source='memory')
             for i,name,count in [(11,'结构性原理',3),(2,'报废假肢',1),(1,'报废轮子',1)]]
    m.update(currentConfirmed=True, schemaVersion=2, squadId='civilization', riskMode='aggressive',
             huntPolicy=dict(mode='prefer'), movementItems=items, endingId='ending_1')
    return m


class OverlayTest(unittest.TestCase):
    def test_layer_two(self):
        m = replay_state()
        nodes = {n['id']:n for n in m['nodes']}
        d = m['idealDomain']
        self.assertEqual(d['sourceNode'],'m301')
        self.assertEqual(d['policy'],'激进')
        self.assertIn('去温栏',d['name'])
        self.assertEqual(set(nodes)-set(d['affected']),{'m0','m2','m3','m103'})
        self.assertEqual([k for k,v in nodes.items() if v.get('ending2Clue')],['m2'])
        self.assertTrue(nodes['m2']['markerRead']['roamer'])
        self.assertEqual(nodes['m2']['type'],'random_event')
        self.assertEqual(nodes['m301']['type'],'combat_elite')
        self.assertTrue(nodes['m301']['idealSource'])
        self.assertNotIn(memory_map.ENDING2_ID, json.dumps(m))

    def test_no_event_leak_or_guess(self):
        v = raw()
        for row in v['nodes']:
            row['attach'] = [memory_map.ENDING2_ID]
            if row['key'] in (2,301):
                row.update(visibility=1 if row['key']==2 else 2, type=None, sub=None)
        m = memory_map.map_candidate(v,16)
        nodes = {n['id']:n for n in m['nodes']}
        self.assertFalse(nodes['m2']['ending2Clue'])
        self.assertFalse(nodes['m100']['ending2Clue'])
        self.assertFalse(nodes['m301']['revealed'])
        self.assertTrue(nodes['m301']['idealSource'])
        self.assertEqual(nodes['m301']['type'],'unknown_fierce')
        for overlay in [None,{'present':False},dict(v['weather'],eye='0'),dict(v['weather'],eye='999')]:
            self.assertIsNone(memory_map.map_candidate(dict(v,weather=overlay),16)['idealDomain'])
        d=memory_map.map_candidate(dict(v,weather=dict(v['weather'],area=None)),16)['idealDomain']
        self.assertEqual(d['affected'],[])
        self.assertFalse(d['areaKnown'])

    def test_domain_reader_drops_unshown_and_fails_locally(self):
        class Sample(memory_run.Reader):
            def obj(self, addr, name):
                return 100
            def ptr(self, addr):
                return addr
            def check(self, ptr, name):
                return ptr
            def string(self, p):
                return {116:'rogue_6_weather_3_c',124:'rogue_6_subweather_3',132:'301'}[p]
            def dictionary(self, *a, **kw):
                return {'301':1,'999':1}
        s=Sample(None,None,None)
        self.assertEqual(s.visible_domain(1,raw()['nodes'])['area'],{'301':1})
        with patch.object(s,'dictionary',side_effect=memory_run.Unavailable('changed')):
            self.assertIsNone(s.visible_domain(1,raw()['nodes']))

    def test_keep_flight_and_refund_once(self):
        m = replay_state()
        plan = server.handle_plan(dict(state=m))
        steps = plan['primary']['steps']
        big = [s for s in steps if s['itemId']==movement_rules.BIG_FLIGHT]
        self.assertEqual(len(big),1)
        self.assertEqual(big[0]['usesAfter'],2)
        self.assertTrue(any(s['nodeId']=='m2' for s in steps))
        self.assertEqual([(s['nodeId'],s['apRefund']) for s in steps if s['apRefund']], [('m301',2)])
        self.assertEqual(m['movementItems'][0]['uses'],3)
        m['movementItems'][0]['hardReserve']=3
        self.assertFalse(any(s['itemId']==movement_rules.BIG_FLIGHT
                             for s in server.handle_plan(dict(state=m))['primary']['steps']))

    def test_first_action_budget_and_cost(self):
        for layer in range(1, 5):
            self.assertEqual([movement_rules.flight_premium(layer,3,k) for k in (3,2,1)],
                             [1.5,3,3.75])
            self.assertGreater(movement_rules.flight_premium(layer,2,2),
                               movement_rules.flight_premium(layer,3,3))
        self.assertEqual(movement_rules.flight_premium(5,3,1),0)
        m = replay_state()
        with patch.object(planner,'MAX_ROUTE_CANDIDATES',60):
            plan=server.handle_plan(dict(state=m))
        self.assertTrue(all(it['itemBest'] for it in plan['flight']['items']))


if __name__=='__main__':
    unittest.main()
