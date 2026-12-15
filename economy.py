"""First-shop comparison, in ingots. Never converts inventory into route score."""
from collections import Counter, defaultdict
import item_effects as effects
import movement_rules as movement

BASE = 'rogue_6_scrap_G_'
class Portfolio:
    def __init__(self, raw, options):
        self.prices = defaultdict(list)
        self.unknown = Counter()
        self.counts = Counter()
        self.passives = Counter()
        for row in raw:
            if not isinstance(row,dict):
                continue
            key = row.get('id')
            if not isinstance(key,str) or key not in effects.CATALOG:
                continue
            info = effects.CATALOG[key]
            if info['kind']=='passive':
                self.passives[key[-2:]] += 1
            if info['kind']!='goods':
                continue
            k, v = key[-2:], row.get('value')
            self.counts[k] += 1
            if type(v) is int and 0 <= v <= 999:
                self.prices[k].append(v)
            else:
                self.unknown[k] += 1
        self.total = sum(map(sum,self.prices.values()))
        options = options if isinstance(options,dict) else {}
        self.prefer = options.get('prefer') is True
        def num(k):
            x = options.get(k,0)
            return x if type(x) is int and 0 <= x <= 99 else 0
        self.hypothesis = {'09':4*num('picked'), '07':num('picked'),
                           '04':3*num('recruits'), '03':num('reveals')}

    def estimate(self, steps, nodes, current, detail=True):
        seen = {current}
        moves = events = battles = bonus = 0
        shop = None
        for s in steps:
            if s['kind']=='reenter':
                continue
            moves += 1
            nid = s['node']
            n = nodes.get(nid) or {}
            t = n.get('type') if (n.get('revealed') and n.get('confirmed')
                                 and n.get('existsConfirmed') is not False) else None
            if s.get('itemId')=='rogue_6_scrap_M_10' and t in movement.SHOP:
                bonus += 4
            fresh = nid not in seen and n.get('completionStatus')=='not-started' and not n.get('completed')
            seen.add(nid)
            if not fresh:
                continue
            battles += t in movement.BATTLE
            events += t in movement.PEACE and t != 'forest_empty'
            if t in movement.SHOP:
                shop=nid
                break
        if not detail and not shop:
            return 0
        delta = {'02':2*battles,'17':6*battles,'10':-2*moves,'15':2*events,
                 '18':10 if shop else 0}
        prices = {k:[max(0,min(999,v+delta.get(k,0))) for v in vs]
                  for k,vs in self.prices.items()}
        gross = sum(map(sum,prices.values()))
        # Only gains realized as a comparison at a fresh shop. Inventory itself
        # was already owned. Exclude missing values, stochastic changes and what-ifs.
        comparison = (gross - self.total + bonus) if shop else 0
        if not detail:
            return comparison
        if not self.counts and not bonus and not shop:
            return None
        lines=[]
        extra=0
        for k,count in sorted(self.counts.items()):
            base=sum(self.prices.get(k,[]))
            now=sum(prices.get(k,[]))
            gain=sum(min(999,v+self.hypothesis.get(k,0))-v for v in prices.get(k,[]))
            extra += gain
            lines.append(dict(name=effects.CATALOG[BASE+k]['name'],count=count,missing=self.unknown[k],
                              initial=base,estimate=now,scenarioGain=gain))
        notes=[]
        for k,desc in [('09','每获得一件零件，板藤'),('07','每获得一件零件，多生苔藓'),
                       ('04','每招募一次，回声玉米'),('03','每揭示一格，雾滚草')]:
            if self.counts[k]:
                notes.append(desc+'合计 +' + str(self.counts[k]*{'09':4,'07':1,'04':3,'03':1}[k]))
        if self.counts['14']:
            notes.append('生逝每件每步消耗 1 锭、估价 +3，余额未核，暂按现价')
        if self.counts['18'] and shop and nodes[shop]['type']=='shop_green':
            notes.append('无缘果卖出可刷新商品，需有剩余刷新次数')
        if self.passives['08'] and shop and any(v>=50 for vs in prices.values() for v in vs):
            notes.append('有单件估价达到 50。实际卖出后才可能触发白模坎诺特')
        return dict(shop=shop,initial=self.total,estimate=gross,delta=gross-self.total,
                    bonus=bonus,comparison=comparison,scenarioGain=extra,lines=lines,
                    missing=sum(self.unknown.values()),notes=notes,prefer=self.prefer)
