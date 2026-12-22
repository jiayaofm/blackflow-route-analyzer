"""Replay evidence-only destinations through the planner; no database writes."""
from pathlib import Path
from collections import Counter,defaultdict
from functools import lru_cache
import argparse,csv,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import item_effects,movement_rules as move,planner,rules,server

def ident(i):
    return f"rogue_6_scrap_M_{i:02d}"

def name(i):
    return item_effects.CATALOG[ident(i)]['name'] if i else '步行'

BASE={i:v for i,v in enumerate((None,1,.75,.75,1.5,1.25,1.25,None,4.5,3,.5,4,1.5,.5,3,.5),0) if v is not None}

@lru_cache(maxsize=1)
def data():
    return server.load_data()

def node(key,pos,typ):
    return dict(id=key,type=typ,gridXY=list(pos),source='memory',revealed=True,
                confirmed=True,existsConfirmed=True,knowledgeReason='confirmed',
                completionStatus='not-started',typeStatus='confirmed')

def engine(rows, reserve=False, prices=None):
    """Use a local map fragment. Rebuild inventory only at the start of a segment."""
    r=rows[0]
    stock={int(k):v for k,v in r['stock'].items()}
    items=[dict(id=ident(i),name=name(i),uses=v,autoRule=True,source='memory')
           for i,v in sorted(stock.items()) if v>0]
    x=y=0
    nodes=[node('p0',(0,0),'forest_empty')]
    edges=[]
    for i,s in enumerate(rows,1):
        x+=s['dx']; y+=s['dy']
        if [x,y] in [n['gridXY'] for n in nodes]:
            raise ValueError("重复位置需要完整地图")
        nodes.append(node(f'p{i}',(x,y),s['target']))
        if s['walk']:
            edges.append({'from':f'p{i-1}','to':f'p{i}','cells':1,'observed':True,
                          'structureStatus':'confirmed','cellsStatus':'confirmed'})
    raw=dict(schemaVersion=2,current="p0",currentConfirmed=True,nodes=nodes,edges=edges,
             layer=r['layer'],ap=r['ap'],comboReserve=reserve,goal=dict(requireExit=False),
             huntPolicy=dict(mode='allow'))
    d=data()
    state=rules.normalize_state(raw,d['nodes'])
    state['movementItems']=items
    ctx=planner.build_context(state,d['nodes'],d['squads'],d['relics'],d['endings'],d['valuations'],[])
    p=planner.Planner(state,ctx,rules.build_graph(state),goal=raw['goal'],max_expansions=1000,warnings=[])
    if prices is not None:
        for it in p.configured_items.values():
            code=int(it['id'][-2:])
            if code in prices:it['keepCost']=prices[code]
    return p

def codes(steps):
    return tuple(int(s['itemId'][-2:]) if s.get('itemId') else 0 for s in steps)

def variants(p,n):
    # Exhaustive independent check on short fixed fragments only.
    def rec(st,prefix):
        if len(prefix)==n:
            yield prefix
            return
        if st.ap<=0 or st.exited:return
        for a in p._moves(st,only=f'p{len(prefix)+1}'):
            nxt,_,step=p._apply(st,a)
            yield from rec(nxt,prefix+(step,))
    return list(rec(p.root(),()))

def rank(steps,weights):
    adjusted=[]
    for s,i in zip(steps,codes(steps)):
        if not i:
            adjusted.append(s)
        else:
            premium=s['keepCost']-BASE[i]
            adjusted.append(dict(s,keepCost=round(weights[i]+premium,2)))
    return move.assignment_key(adjusted)

def replay(rows, reserve=False):
    p=engine(rows,reserve,BASE)
    ways=variants(p,len(rows))
    actual=tuple(r["actual"] for r in rows)
    if not any(codes(s)==actual for s in ways):
        return None
    return ways

def label(r):return r['group']+str(r['seq'])

def inspect(obj):
    pool=[]
    for r in obj['rows']:
        ways=replay([r])
        if ways is None:
            print("rejected",label(r),r["target"],name(r["actual"]),r['dx'],r['dy'])
            continue
        options=[s for s in ways if s[0].get("itemId")]
        pool.append((r,options))
    return pool

# One inversion at a time. These are tests of ordering, not estimated game values.
TRIALS={4:.65, 8:3.5, 1:.65, 5:.70, 6:1.10, 2:.85}

def prediction(ways,weights):
    return codes(min(ways,key=lambda s:rank(s,weights)))

def train(cases):
    """Fit one change. Votes from several different games are required."""
    trials=[]
    for code,price in TRIALS.items():
        proposed={**BASE,code:price}
        gains=Counter()
        changed=0
        for r,options in cases:
            if r['walk'] or len(options)<2:
                continue
            prev=prediction(options,BASE)[0]
            nxt=prediction(options,proposed)[0]
            if prev!=nxt:
                changed+=1
                gains[r['group']]+=int(nxt==r['actual'])-int(prev==r['actual'])
        net=sum(gains.values())
        improved=sum(n>0 for n in gains.values())
        if changed>=8 and improved>=3 and net>=3:
            trials.append((net,improved,-code,proposed))
    return max(trials)[-1] if trials else BASE

def score_summary(records):
    n=len(records)
    before=sum(a==truth for truth,a,b in records)
    after=sum(b==truth for truth,a,b in records)
    return dict(样本=n,原命中=before,留出命中=after,
                原一致率=f"{before/n:.1%}" if n else "",
                留出一致率=f"{after/n:.1%}" if n else "",
                改对=sum(a!=truth and b==truth for truth,a,b in records),
                改错=sum(a==truth and b!=truth for truth,a,b in records))

def run_assignment(rows,weights):
    """Check the shipped fixed-route solver against exhaustive enumeration.

    The costliest feasible combination seeds the solver independently of the label.
    All combinations must visit the given map cells in order.
    """
    eng=engine(rows,prices=weights)
    ways=variants(eng,len(rows))
    optimum=min(ways,key=move.assignment_key)
    steps=max(ways,key=move.assignment_key)
    witness=dict(path=['p0']+[f'p{i+1}' for i in range(len(rows))],
                 steps=steps,score=sum(s['gain'] for s in steps))
    best=eng.assign_path(witness,lambda _:True)['steps']
    assert move.assignment_key(best)==move.assignment_key(optimum), [label(r) for r in rows]
    return codes(best)

def emit(folder,filename,rows):
    if not rows:return
    with (folder/filename).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def evaluate(obj,folder):
    if obj['version']!=1 or obj['count']!=sum(obj['screen'].values()):
        raise ValueError('输入数量不符')
    targets={t['id']:t['name'] for t in data()['nodes']['types']}
    lookup={(r['group'],r['seq']):r for r in obj['rows']}
    if len(lookup)!=len(obj['rows']):raise ValueError('重复动作')
    if any(not 0<=r['delay']<=10 or r['ap']<1 or r['walk'] not in (0,1)
           or not r['stock'].get(str(r['actual'])) for r in lookup.values()):
        raise ValueError('无可核验的近帧库存、行动力或通路')
    if len(lookup)!=obj['screen']['已配对']:
        raise ValueError('缺少配对动作')
    cases=inspect(obj)
    if len(cases)!=len(lookup):
        raise ValueError('实际动作与当前移动规则不符，请先核实样本')
    groups=sorted({r['group'] for r,v in cases})
    folds={g:train([(r,v) for r,v in cases if r['group']!=g]) for g in groups}
    fit=train(cases)
    results=defaultdict(list)
    bygame=defaultdict(list)
    detail=[]
    for r,options in cases:
        g=r['group']
        truth=r['actual']
        guess=prediction(options,BASE)[0]
        new=prediction(options,folds[g])[0]
        record=(truth,guess,new)
        results['全部可回放动作，仅比较加工品'].append(record)
        if len(options)>1:
            results['至少两件可达加工品，限定已选加工品'].append(record)
        reserved_label=''
        reserved_new=''
        if not r['walk'] and len(options)>1:
            results['主评估：无直连且至少两件可达'].append(record)
            bygame[g].append(record)
            reachable={codes(s)[0] for s in options}
            big={i for i in reachable if ident(i) in move.BIG_FLIGHTS}
            if big and reachable-big:
                results['大飞与其他加工品均可达，是否用大飞'].append(
                    tuple(i in big for i in record))
                if 15 in reachable:
                    results['鸣笛与大飞均可达，具体加工品'].append(record)
            # A separate stress test. The visible inventory may understate reserves.
            # Include even the misses when the player's action would be disallowed.
            reserved=variants(engine([r],reserve=True,prices=BASE),1)
            pair=tuple(prediction(reserved,weights)[0] if reserved else None
                       for weights in (BASE,folds[g]))
            reserved_new=name(pair[1]) if pair[1] is not None else '无可用加工品'
            results['开启五层预留，原主评估全部，含受限动作'].append((truth,*pair))
            if not any(codes(s)==(truth,) for s in reserved):
                reserved_label='玩家走法受限'
            elif len(reserved)<2:
                reserved_label='仅余一种'
            else:
                reserved_label='仍可比较'
                results['开启五层预留，玩家走法合法且仍有选择'].append((truth,*pair))
        old_move=run_assignment([r],BASE)[0]
        new_move=run_assignment([r],folds[g])[0]
        assert (old_move,new_move)==((0,0) if r['walk'] else (guess,new))
        # Check the actual defaults independently from the two explicit price lists.
        if all(move.WEIGHTS.get(ident(i))==v for i,v in folds[g].items()):
            assert run_assignment([r],None)==(new_move,), label(r)
        if r['walk'] or len(options)>1:
            results['加入一步步行，剔除唯一走法'].append((truth,old_move,new_move))
        if r['walk']:
            results['直连处仍使用道具的记录'].append((truth,old_move,new_move))
        if not r['walk'] and len(options)>1 and any(codes(s)==(4,) for s in options):
            results['主评估中含重弹簧'].append(record)
        if not r['walk'] and len(options)>1 and any(codes(s)==(8,) for s in options):
            results['主评估中含喷气背包'].append(record)
        detail.append(dict(编号=label(r),分组=g,楼层=r['layer'],行动力=r['ap'],目标=r['target'],
                       节点名称=targets.get(r['target'],r['target']),横移=r['dx'],下移=r['dy'],一步可走=r['walk'],前帧间隔秒=r['delay'],
                       可见库存='、'.join(name(int(i))+'×'+str(v) for i,v in r['stock'].items()),
                       可达加工品='、'.join(name(codes(v)[0]) for v in options),
                       实际=name(truth),旧版仅道具=name(guess),留出仅道具=name(new),
                       旧版含步行=name(old_move),留出含步行=name(new_move),
                       主评估='是' if not r['walk'] and len(options)>1 else '否',
                       开启预留=reserved_label,预留后选择=reserved_new,
                       调整结果='改对' if guess!=truth and new==truth else '改错' if guess==truth and new!=truth else '一致' if new==truth else '未命中'))
    chain_detail=[]
    for g,a,b in obj['chains']:
        rows=[lookup[g,i] for i in range(a,b+1)]
        actual=tuple(r['actual'] for r in rows)
        ways=replay(rows)
        record=dict(组=g,起序=a,止序=b,实际=' → '.join(map(name,actual)),旧版='',留出='',备注='')
        chain_detail.append(record)
        if not ways:
            record['备注']='首帧资源或出口规则不能独立复现，剔除'
            continue
        old=run_assignment(rows,BASE)
        new=run_assignment(rows,folds[g])
        if all(move.WEIGHTS.get(ident(i))==v for i,v in folds[g].items()):
            assert run_assignment(rows,None)==new, (g,a,b)
        record.update(旧版=' → '.join(map(name,old)),留出=' → '.join(map(name,new)))
        match=next(s for s in ways if codes(s)==actual)
        drift=any(rows[i]['ap']-s['cost']+s.get('apRefund',0)!=rows[i+1]['ap'] for i,s in enumerate(match[:-1]))
        record['备注']='另有行动力变化，仅作敏感性复查' if drift else '行动力连续'
        results['可走通的连续片段，含步行'].append((actual,old,new))
        if not drift:
            results['行动力连续的片段，含步行'].append((actual,old,new))
    summary=[dict(口径=k,**score_summary(v)) for k,v in results.items()]
    group_rows=[dict(留出局=g,**score_summary(bygame[g]),训练选择='、'.join(name(i)+' '+str(v) for i,v in folds[g].items() if BASE[i]!=v) or '原权重') for g in groups]
    folder.mkdir(parents=True,exist_ok=True)
    emit(folder,'回测汇总.csv',summary)
    emit(folder,'逐局留出.csv',group_rows)
    emit(folder,'逐步核对.csv',detail)
    emit(folder,'连续路线.csv',chain_detail)
    for r in summary:
        print(r['口径'],r['样本'],r['原命中'],r['留出命中'],r['原一致率'],r['留出一致率'],r['改对'],r['改错'])
    print('按全部可用局拟合的修改', {name(i):v for i,v in fit.items() if BASE[i]!=v})
    return fit,summary,group_rows

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--cases',type=Path,default=Path(__file__).resolve().parents[1]/'data/eval/allocation-cases.json')
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    evaluate(json.loads(args.cases.read_bytes()),args.out)

if __name__=='__main__':
    main()
