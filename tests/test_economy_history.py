"""Offline inventory, economic tiebreak and local evidence store."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from test_movement_rules import node,item
from economy import Portfolio
import history_db as h
import server

def part(code,price=None):
    return dict(id='rogue_6_scrap_'+code,value=price)

def sample():
    return dict(schemaVersion=2,nodes=[node("a",0,0),node("b",0,1,"shop_green")],edges=[],
                current='a',currentConfirmed=True,ap=1,difficulty=16,layer=4,squadId='civilization',
                movementItems=[item(10,2)],ownedParts=[part('G_09',112),part('P_08'),part('G_18',4)],
                economy={'picked':3},goal=dict(requireExit=False))

class Economics(unittest.TestCase):
    def test_first_shop_and_scenario(self):
        st=sample()
        primary=server.handle_plan(dict(state=st))['primary']
        e=primary['economy']
        self.assertEqual((e['initial'],e['delta'],e['bonus'],e['comparison'],e['scenarioGain']),(116,10,4,14,12))
        self.assertIn('白模坎诺特',''.join(e['notes']))
        st['economy']={'picked':90,'prefer':True}
        self.assertEqual(primary['score'],server.handle_plan(dict(state=st))['primary']['score'])

    def test_passive_stacking_once(self):
        st=sample()
        st.update(ownedParts=[part('P_01')]*2,nodes=[node('a',0,0),node('b',1,0),node('c',1,1)],
                  movementItems=[item(2,2)],ap=2)
        steps=server.handle_plan(dict(state=st))['primary']['steps']
        self.assertIn('白模鸟 ×2',''.join(steps[0]['inventoryNotes']))
        self.assertNotIn('白模鸟',''.join(steps[1]['inventoryNotes']))

    def test_no_unconfirmed_or_repeat_sales(self):
        ns={'s':node('s',0,1,'shop_yellow',False),'t':node('t',0,2,'shop_green')}
        p=Portfolio([part('G_18',1),part('G_10',3)],{})
        steps=[dict(kind='move',node=i) for i in 'stt']
        self.assertIsNone(p.estimate(steps[:1],ns,'a')['shop'])
        self.assertIsNone(p.estimate(steps,ns,'t')['shop'])
        self.assertEqual(p.estimate(steps,ns,'a')['comparison'],7)
        ns['t']['completed']=True
        self.assertEqual(p.estimate(steps,ns,'a',False),0)

    def test_no_fabricated_price(self):
        p=Portfolio([part('G_09'),part('G_09',10),part('G_07',2),part('G_03',5),part('G_04',9)],
                    dict(picked=3,recruits=2,reveals=1))
        e=p.estimate([],{},None)
        self.assertEqual((e['missing'],e['estimate'],e['scenarioGain']),(1,26,22))
        self.assertEqual(e['comparison'],0)

    def test_real_tie(self):
        st=sample()
        # Two movement items with the same destination and item cost.
        st['movementItems']=[dict(item(2,1),keepCost=.75),dict(item(10,1),keepCost=.75)]
        st['movementItems'][0]['name']='A'
        st['movementItems'][1]['name']='Z'
        a=server.handle_plan(dict(state=st))['primary']
        st['economy']['prefer']=True
        b=server.handle_plan(dict(state=st))['primary']
        self.assertEqual((a['steps'][0]['item'],b['steps'][0]['item']),('A','Z'))
        self.assertEqual(a['score'],b['score'])

class History(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mock=patch.object(h,'DB',Path(tmp.name)/'test.sqlite3')
        mock.start()
        self.addCleanup(mock.stop)

    def test_seed_and_integrity(self):
        a=h.summary()
        self.assertEqual(a,h.summary())
        self.assertEqual(a['totals'],dict(bought=729,sold=559))
        self.assertEqual(a['count'],dict(run=3,decision=8,actual=8,prediction=24,movement=29,shop=10,trade=143,fog=44))
        self.assertEqual(a['patterns'][0]['confidence'],.75)
        self.assertEqual(a['movementRuns'],1)
        with h.connect() as db:
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
            self.assertEqual(db.execute("SELECT sum(ingots) FROM trade WHERE item_id='rogue_6_scrap_G_09'").fetchone()[0],268)

    def test_count_only_distinct_runs_with_movement(self):
        with h.connect() as db:
            db.execute("INSERT INTO run(id,source,origin) VALUES ('extra','sample','replay')")
            db.execute("INSERT INTO movement(run_id,seq,item_id,target_type) "
                       "SELECT 'extra',seq,item_id,target_type FROM movement ORDER BY seq LIMIT 2")
        self.assertEqual(h.summary()['movementRuns'],2)

    def test_separate_prediction_and_outcome(self):
        st=sample()
        st['memorySession']='not-for-db'
        req=dict(action='save',state=st,run='复盘甲')
        result=h.record(req)
        self.assertTrue(result['added'])
        st['revision']=999
        st['economy']['picked']=99
        self.assertFalse(h.record(req)['added'])
        self.assertEqual(h.summary()['count']['actual'],8)
        actual=dict(action='actual',key=result['key'],node='b',mode='item',itemId=item(10,2)['id'],nextAp=0)
        h.record(actual)
        h.record(dict(actual,nextAp=3))
        self.assertEqual(h.summary()['count']['actual'],9)
        self.assertEqual(h.summary()['live'][0]['next_ap'],3)
        self.assertTrue(all(r['total']==1 and r['n']==1 for r in h.summary()['held']))
        self.assertEqual(len(h.summary()['held']),3)
        with h.connect() as db:
            self.assertNotIn('not-for-db',db.execute('SELECT state_json FROM decision WHERE id=?',(result['key'],)).fetchone()[0])
            self.assertEqual(db.execute('SELECT count(*) FROM held').fetchone()[0],3)
        for bad in [dict(node='none'),dict(mode='reenter'),dict(nextAp=-1),dict(itemId='fake'),dict(key='replay-A-I')]:
            with self.assertRaises(ValueError): h.record(dict(actual,**bad))

    def test_held_relic_and_no_hindsight(self):
        st=sample()
        req=dict(action='save',state=st,run='复盘乙',
                 relics=[dict(id='rogue_6_relic_cargo_2',count=2,used=False),
                         dict(id='rogue_6_relic_final_8',count=1,used=True)])
        key=h.record(req)['key']
        self.assertFalse(h.summary()['held'])
        h.record(dict(action='actual',mode='move',node='b',key=key))
        self.assertIn('悲伤的红',[r['item'] for r in h.summary()['held']])
        self.assertNotIn('祭日之契',[r['item'] for r in h.summary()['held']])

    def test_random_not_predicted_but_can_be_recorded(self):
        st=sample()
        st['ownedParts']+=[dict(part('M_07'),remainingUses=1),dict(part('M_06'),remainingUses=0)]
        key=h.record(dict(action='save',run='独立局',state=st))['key']
        self.assertNotIn(part('M_06')['id'],h.summary()['live'][0]['items'])
        h.record(dict(action='actual',mode='item',itemId=part('M_07')['id'],node='b',key=key))
        self.assertEqual(h.summary()['live'][0]['item_id'],part('M_07')['id'])

    def test_no_invalid_run(self):
        for run in ('','../foo','A'*100):
            with self.assertRaises(ValueError): h.record(dict(action='save',state=sample(),run=run))

if __name__=='__main__': unittest.main()
