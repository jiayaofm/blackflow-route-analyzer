"""Visible-only map regressions, including the 2026-12-12 player screenshot."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from memory_map import EVENTS, display, map_candidate
from movement_rules import RULES, reach
import server


def sample():
    return json.loads(Path(__file__).with_name('memory_visible.json').read_bytes())


class VisibleMapTest(unittest.TestCase):
    def test_player_screen(self):
        grid = map_candidate(sample(), 16)
        self.assertEqual((grid['layer'], grid['ap'], grid['current']), (1, 6, 'm201'))
        self.assertEqual((len(grid['nodes']),len(grid['edges'])), (13,12))
        self.assertTrue(all(e['unitCandidate'] and not e['observed'] for e in grid['edges']))
        rows = sorted(grid['nodes'],key=lambda n:(n['y'],n['x']))
        self.assertEqual([n['id'] for n in rows],
                         ['m102','m202','m302','m402','m1','m101','m201','m301','m401',
                          'm0','m100','m200','m300'])
        self.assertEqual([n['type'] for n in rows],
                         ['unknown_sly','combat_normal','unknown_sly','dangerous_end',
                          'unknown_fierce','forest_empty','forest_empty','forest_empty','unknown_sly',
                          'unknown_sly','forest_empty','combat_normal','unknown_sly'])
        self.assertTrue(all(not n['confirmed'] for n in rows))
        self.assertEqual(sum(n['unlabeledDot'] for n in rows),4)
        self.assertEqual(sum(n['knowledgeReason']=='game-fog' for n in rows),6)

    def test_route_after_review(self):
        grid=map_candidate(sample(),16)
        grid.update(currentConfirmed=True,schemaVersion=2)
        for n in grid['nodes']:
            if n['revealed']:
                n.update(confirmed=True,typeStatus='confirmed',knowledgeReason='confirmed',inferred=False)
        for e in grid['edges']:
            e.update(observed=True,cellsKnown=True,cells=1,cellsStatus='confirmed',structureStatus='confirmed')
        result=server.handle_plan(dict(state=grid))
        self.assertTrue(result['meta']['exit']['known'])
        self.assertEqual(result['meta']['exit']['distance'],5)
        self.assertEqual(result['meta']['exit']['node'],'m402')
        self.assertEqual(result['meta']['exit']['path'],['m201','m200','m300','m301','m302','m402'])
        if result.get('primary'):
            self.assertFalse(set(result['primary']['nodes']) & {'m0','m1','m102','m300','m302','m401'})

    def test_no_type_leak(self):
        for code,kind in [(1,'unknown_sly'),(2,'unknown_fierce'),(3,'unknown'),(8,'unknown')]:
            item = display(dict(shown=True,visibility=code,type=8388608,sub=0))
            self.assertEqual(item['type'],kind)
            self.assertFalse(item['revealed'] or item['unlabeledDot'] or item['label'])
        self.assertEqual(display(dict(shown=False,visibility=0,type=4,sub=0))['type'],'unknown')

    def test_exit_masks(self):
        self.assertEqual([EVENTS[i] for i in (4,4194304,8388608,16777216)],
                         ['boss_exit','winding_path','dangerous_end','dangerous_path'])
        self.assertEqual(EVENTS[134217728], 'resident')
        self.assertEqual(EVENTS[268435456], 'forest_empty')
        for code,sub in [(8388608,1),(8388608,None),(8,0),(True,0),(65537,0)]:
            self.assertFalse(display(dict(shown=True,visibility=0,type=code,sub=sub))['revealed'])

    def test_confirmed_shops(self):
        nodes={str(code):dict(confirmed=True,**display(dict(shown=True,type=code,sub=0)))
               for code in (4096,2097152,33554432,4194304)}
        selected = reach(RULES['rogue_6_scrap_M_10'],nodes)
        self.assertEqual(set(selected['ids']),{'4096','2097152'})

    def test_catalog(self):
        types = {n['id'] for n in server.load_data()['nodes']['types']}
        self.assertEqual(len(EVENTS),21)
        self.assertFalse(set(EVENTS.values())-types)

    def test_zone_variants(self):
        for ident, layer in [('zone_4_1',4),('zone_7',7),('zone_portal_normal_3_2',None)]:
            raw = sample()
            raw['zoneId'] = ident
            self.assertEqual(map_candidate(raw,16)['layer'],layer)


if __name__ == '__main__':
    unittest.main()
