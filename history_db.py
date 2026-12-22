"""Local decision journal. Predictions and confirmed player actions are stored separately."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import re
import sqlite3

from item_effects import CATALOG

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'local-data/blackflow.sqlite3'
TYPES = {n['id']:n['name'] for n in json.loads((ROOT/'data/nodes.json').read_bytes())['types']}
VERSION = '20261217.1'
SCHEMA = """
CREATE TABLE IF NOT EXISTS run(
 id TEXT PRIMARY KEY, source TEXT NOT NULL, origin TEXT NOT NULL, difficulty INTEGER, squad TEXT, ending TEXT);
CREATE TABLE IF NOT EXISTS item(id TEXT PRIMARY KEY, name TEXT, kind TEXT, effect TEXT);
CREATE TABLE IF NOT EXISTS movement(
 run_id TEXT REFERENCES run, seq INTEGER, area TEXT, video_sec REAL, item_id TEXT REFERENCES item,
 target_type TEXT, context TEXT, verification TEXT, PRIMARY KEY(run_id,seq));
CREATE TABLE IF NOT EXISTS shop(
 run_id TEXT REFERENCES run, seq INTEGER, area TEXT, merchant TEXT, video_seconds TEXT, note TEXT,
 PRIMARY KEY(run_id,seq));
CREATE TABLE IF NOT EXISTS trade(
 run_id TEXT, shop_seq INTEGER, direction TEXT CHECK(direction IN ('buy','sell')),
 ordinal INTEGER, ingots INTEGER NOT NULL CHECK(ingots>=0), item_id TEXT REFERENCES item,
 PRIMARY KEY(run_id,shop_seq,direction,ordinal), FOREIGN KEY(run_id,shop_seq) REFERENCES shop);
CREATE TABLE IF NOT EXISTS fog(
 run_id TEXT REFERENCES run, area TEXT, cell TEXT, opening_sec REAL, reveal_sec REAL,
 family TEXT, truth TEXT, assumed_template TEXT, distance INTEGER, candidates TEXT,
 PRIMARY KEY(run_id,area,cell));
CREATE TABLE IF NOT EXISTS decision(
 id TEXT PRIMARY KEY, run_id TEXT REFERENCES run, layer INTEGER, source_time TEXT, scope TEXT,
 state_json TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS prediction(
 decision_id TEXT REFERENCES decision, version TEXT, policy TEXT, best_node TEXT, best_mode TEXT,
 item_name TEXT, score REAL, route_json TEXT NOT NULL, PRIMARY KEY(decision_id,version,policy));
CREATE TABLE IF NOT EXISTS actual(
 decision_id TEXT PRIMARY KEY REFERENCES decision, node TEXT NOT NULL, mode TEXT NOT NULL, item_id TEXT REFERENCES item,
 next_ap INTEGER, origin TEXT NOT NULL, recorded TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS held(
 decision_id TEXT REFERENCES decision, item_id TEXT REFERENCES item, qty INTEGER, PRIMARY KEY(decision_id,item_id));
CREATE VIEW IF NOT EXISTS balances AS
 SELECT run_id,shop_seq, SUM(CASE WHEN direction='sell' THEN ingots ELSE 0 END) AS sold,
 SUM(CASE WHEN direction='buy' THEN ingots ELSE 0 END) AS bought FROM trade GROUP BY run_id,shop_seq;
CREATE VIEW IF NOT EXISTS observed_pairs AS
 WITH pairs AS (SELECT item_id,target_type,count(*) n,count(distinct run_id) runs FROM movement GROUP BY 1,2),
 freq AS (SELECT *,sum(n) OVER() total,sum(n) OVER(PARTITION BY item_id) a,
 sum(n) OVER(PARTITION BY target_type) b FROM pairs)
 SELECT item_id,target_type,n,runs,total,a,b,1.0*n/total support,1.0*n/a confidence,
 1.0*n*total/(a*b) lift FROM freq;
CREATE VIEW IF NOT EXISTS observed_choices AS
 SELECT d.run_id,d.id,d.layer,d.scope,d.state_json,a.node,a.mode,a.item_id,a.next_ap,a.origin
 FROM decision d JOIN actual a ON d.id=a.decision_id;
-- Only manual choices with a known destination type enter the local association sample.
-- Each observation contributes once to the base count, even if it has many items.
CREATE VIEW IF NOT EXISTS manual_targets AS
 SELECT o.id,o.run_id,o.layer,o.mode,o.item_id,json_extract(n.value,'$.type') target_type
 FROM observed_choices o JOIN json_each(o.state_json,'$.nodes') n
 ON json_extract(n.value,'$.id')=o.node WHERE o.origin='manual'
 AND json_extract(n.value,'$.confirmed')=1 AND json_extract(n.value,'$.revealed')=1
 AND json_extract(n.value,'$.type') NOT IN ('unknown','unknown_sly','unknown_fierce');
CREATE VIEW IF NOT EXISTS held_pairs AS
 WITH f AS (SELECT h.item_id,t.target_type,count(*) n,count(DISTINCT t.run_id) runs
 FROM manual_targets t JOIN held h ON t.id=h.decision_id GROUP BY 1,2),
 base AS (SELECT target_type,count(*) b FROM manual_targets GROUP BY 1),
 stats AS (SELECT f.*,sum(n) OVER(PARTITION BY item_id) a,base.b,
 (SELECT count(*) FROM manual_targets) total FROM f JOIN base USING(target_type))
 SELECT *,1.0*n/total support,1.0*n/a confidence,1.0*n*total/(a*b) lift FROM stats;
"""

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':'))


def seed(db):
    db.executemany('INSERT INTO item VALUES(?,?,?,?)',
        [(k,v['name'],v['kind'],v['effect']) for k,v in CATALOG.items()])
    r=json.loads((ROOT/'data/history_20261212.json').read_bytes())
    run='C-20261212'
    db.execute('INSERT INTO run VALUES(?,?,?,?,?,?)',(run,r['source'],'settlement',16,'civilization',r['ending']))
    db.executemany('INSERT INTO movement VALUES(?,?,?,?,?,?,?,?)',[(run,*m) for m in r['moves']])
    # Only tag lines whose item identity has also been transcribed.
    sales={2:[10],4:[4,2,2,4,4],6:[14,9],8:[10,18,5,5,9],10:[8,8,8,11,7,8]}
    for seq,zone,name,sec,buy,sell,note in r['shops']:
        db.execute('INSERT INTO shop VALUES(?,?,?,?,?,?)',(run,seq,zone,name,sec,note))
        for direction,values in [('buy',buy),('sell',sell)]:
            for i,amount in enumerate(values):
                key=None
                if direction=='sell' and seq in sales:
                    key=f'rogue_6_scrap_G_{sales[seq][i]:02d}'
                db.execute('INSERT INTO trade VALUES(?,?,?,?,?,?)',(run,seq,direction,i+1,amount,key))
    ids={}
    for c in json.loads((ROOT/'docs/已知地图回归-20261212.json').read_bytes())['cases']:
        run=ids[c['id'][0]]=c['runId']
        db.execute('INSERT OR IGNORE INTO run VALUES(?,?,?,?,?,?)',(run,c['bv'],'replay',16,'civilization',None))
        key='replay-'+c['id']
        db.execute('INSERT INTO decision(id,run_id,layer,source_time,scope,state_json) VALUES(?,?,?,?,?,?)',
                   (key,run,c['input']['layer'],c['beforeAt'],c['scope'],dump(c['input'])))
        actual=c['actual']
        db.execute('INSERT INTO actual VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP)',
                   (key,actual['nodeId'],actual['mode'],None,actual['apAtNextSnapshot'],'video'))
        for policy,v in [('aggressive/auto',c['baseline']),*c['sensitivity'].items()]:
            p=v['primary']
            db.execute('INSERT INTO prediction VALUES(?,?,?,?,?,?,?,?)',
                       (key,'baseline-20261212',policy,p['nodeId'],p['mode'],p.get('item'),p['score'],dump(v)))
    for c in json.loads((ROOT/'docs/迷雾回放-20261212.json').read_bytes()):
        for x in c['tests']+c.get('heldOut',[]):
            db.execute('INSERT INTO fog VALUES(?,?,?,?,?,?,?,?,?,?)',
                (ids[c['id'][0]],c['id'][1:],x.get('key') or x['id'],c['opening']/3,x['tick']/3,
                 x['before'],x.get('truth') or 'lose_and_gain',c.get('template'),x.get('distance'),
                 dump(x['candidates']) if 'candidates' in x else None))


@contextmanager
def connect():
    DB.parent.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(DB,timeout=6)
    db.row_factory=sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            if db.execute('PRAGMA user_version').fetchone()[0] in (0,1):
                db.execute('BEGIN IMMEDIATE')
                version=db.execute('PRAGMA user_version').fetchone()[0]
                if version in (0,1):
                    for stmt in SCHEMA.split(';'):
                        if stmt.strip():
                            db.execute(stmt)
                    if version==0:
                        seed(db)
                    db.execute('PRAGMA user_version=2')
            if db.execute('PRAGMA user_version').fetchone()[0]!=2:
                raise RuntimeError('unsupported history schema')
            yield db
    finally:
        db.close()


def summary():
    with connect() as db:
        count={name:db.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in
               ('run','movement','fog','shop','trade','decision','prediction','actual')}
        totals=dict(db.execute('SELECT sum(sold) sold,sum(bought) bought FROM balances').fetchone())
        patterns=[dict(dict(r),item=CATALOG[r['item_id']]['name'],target=TYPES[r['target_type']])
                  for r in db.execute('SELECT * FROM observed_pairs ORDER BY n DESC,item_id,target_type')]
        held=[dict(dict(r),item=CATALOG[r['item_id']]['name'],target=TYPES.get(r['target_type'],'待核'))
              for r in db.execute('SELECT * FROM held_pairs ORDER BY runs DESC,n DESC,item_id,target_type LIMIT 100')]
        live=[]
        sql="""SELECT d.id,d.layer,d.run_id,d.created,d.state_json,p.best_node,p.best_mode,p.item_name,
               a.node,a.mode,a.item_id,a.next_ap FROM decision d
               JOIN prediction p ON d.id=p.decision_id LEFT JOIN actual a ON a.decision_id=d.id
               WHERE d.scope='manual' AND p.rowid=(SELECT max(rowid) FROM prediction WHERE decision_id=d.id) ORDER BY a.node IS NOT NULL,d.rowid DESC"""
        for r in db.execute(sql):
            if len(live)>=50 and r['node'] is not None:
                break
            entry=dict(r)
            st=json.loads(entry.pop('state_json'))
            entry['targets']=targets(st)
            entry['items']=available(st)
            live.append(entry)
        movement_runs = db.execute('SELECT COUNT(DISTINCT run_id) FROM movement').fetchone()[0]
        return dict(count=count,totals=totals,patterns=patterns,held=held,live=live,
                    movementRuns=movement_runs)


def targets(st):
    return {n['id']:TYPES.get(n.get('type'),'待核') for n in st['nodes'] if n.get('existsConfirmed') is not False}


def available(st):
    items={}
    for v in st.get('movementItems',[])+st.get('ownedParts',[]):
        k=v.get('id')
        count=v.get('remainingUses',v.get('uses'))
        if k in CATALOG and CATALOG[k]['kind']=='move' and type(count) is int and count>0:
            items[k]=CATALOG[k]['name']
    return items


def keep(row,keys):
    return {k:row[k] for k in keys.split() if k in row}


def snapshot(raw):
    # Allowlist planner state. No image, memory address, session string or application config.
    st=keep(raw,'schemaVersion difficulty squadId layer current currentConfirmed ap goal relicIds riskMode huntPolicy endingId civilization constraints endingProgress exited nextLayerApDelta')
    marks = raw.get("endingMarks")
    if isinstance(marks, dict) and marks.get("layer") == st.get("layer"):
        st["endingMarks"] = keep(marks, "layer alpha beta prayer pact")
    if raw.get("historySide") is True:
        st["historySide"] = True
    st['resource']=keep(raw.get('resource') or {},
                        'originium originiumKnown inventoryKnown saleValue hope life huntCount collectibles')
    # Display-only what-ifs and volatile timestamps must not produce extra observations.
    st['economy']={'prefer':(raw.get('economy') or {}).get('prefer') is True}
    for group,keys,limit in [
        ('nodes','id x y gridXY source type confirmed existsConfirmed knowledgeReason typeStatus completionStatus completed revealed unknownKind idealSource idealDomain repeatable locked',100),
        ('edges','from to cells observed cellsStatus structureStatus cellsKnown source',400),
        ('ownedParts','id value remainingUses',512),('ownedRelics','id count used layer',512),('movementItems','id name uses charges apCost autoRule source reach hardReserve keepCost highValueGain crossLayer',64)]:
        data=raw.get(group,[])
        if not isinstance(data,list) or len(data)>limit or any(not isinstance(r,dict) for r in data):
            raise ValueError()
        st[group]=[keep(r,keys) for r in data]
    if (not st['nodes'] or not all(isinstance(x.get('id'),str) and isinstance(x.get('type'),str) for x in st['nodes'])
            or len({x['id'] for x in st['nodes']})!=len(st['nodes'])):
        raise ValueError()
    if type(st.get('layer')) is not int or type(st.get('difficulty')) is not int:
        raise ValueError()
    return st


def record(body):
    if not isinstance(body,dict):
        raise ValueError()
    if body.get('action')=='actual':
        key=body['key']
        with connect() as db:
            row=db.execute("SELECT state_json FROM decision WHERE id=? AND scope='manual'",(key,)).fetchone()
            if row is None:
                raise ValueError()
            state=json.loads(row[0])
            mode,node,ap=body['mode'],body['node'],body.get('nextAp')
            if node not in targets(state) or (ap is not None and (type(ap) is not int or not 0<=ap<=999)):
                raise ValueError()
            if mode not in ('move','item','reenter') or ((mode=='reenter')!=(node==state['current'])):
                raise ValueError()
            item=body.get('itemId') if mode=='item' else None
            if mode=='item' and item not in available(state):
                raise ValueError()
            db.execute("""INSERT INTO actual VALUES(?,?,?,?,?,'manual',CURRENT_TIMESTAMP)
                ON CONFLICT(decision_id) DO UPDATE SET node=excluded.node,mode=excluded.mode,
                item_id=excluded.item_id,next_ap=excluded.next_ap,recorded=CURRENT_TIMESTAMP""",
                (key,node,mode,item,ap))
        return dict(saved=True)
    if body.get('action')!='save' or not re.fullmatch(r'[\w.-]{1,36}',body['run']):
        raise ValueError()
    run='local-'+body['run']
    payload=dict(body['state'])
    payload['ownedRelics']=body.get('relics',[])
    st=snapshot(payload)
    raw=dump(st)
    key=hashlib.sha256((run+'\n'+raw).encode()).hexdigest()
    # Reproduce the current result locally. Do not accept scores supplied by clients.
    import server
    result=server.handle_plan(dict(state=body['state'],topK=3,nextK=2))
    primary=result.get('primary')
    if not primary or not primary['steps']:
        raise ValueError()
    first=primary['steps'][0]
    with connect() as db:
        db.execute('INSERT OR IGNORE INTO run VALUES(?,?,?,?,?,?)',(run,body['run'],'manual',st['difficulty'],st.get('squadId'),None))
        prev=db.execute('SELECT difficulty,squad FROM run WHERE id=?',(run,)).fetchone()
        if tuple(prev)!=(st['difficulty'],st.get('squadId')):
            raise ValueError()
        db.execute("INSERT OR IGNORE INTO decision(id,run_id,layer,scope,state_json) VALUES(?,?,?,'manual',?)",
                   (key,run,st['layer'],raw))
        from collections import Counter
        owned=Counter(x.get('id') for x in st['ownedParts'] if x.get('id') in CATALOG and x.get('remainingUses')!=0)
        for relic in st['ownedRelics']:
            k,n=relic.get('id'),relic.get('count')
            if not relic.get('used') and type(n) is int and 0<n<=999 and k in CATALOG and CATALOG[k]['kind']=='relic':
                owned[k]+=n
        for ident in set(st.get('relicIds') or []):
            for k,v in CATALOG.items():
                if v.get('plannerId')==ident:
                    owned[k]=max(1,owned[k])
        db.executemany('INSERT OR IGNORE INTO held VALUES(?,?,?)',[(key,k,v) for k,v in owned.items()])
        added=db.execute('INSERT OR IGNORE INTO prediction VALUES(?,?,?,?,?,?,?,?)',
            (key,VERSION,'live',first['nodeId'],first['mode'],first.get('item'),primary['score'],
             dump(keep(result,'primary alternative routes')))).rowcount
    return dict(saved=True,key=key,added=bool(added))
