"""Shop purchasing power and a separate first-shop comparison in ingots."""
from collections import Counter, defaultdict
from typing import NamedTuple
import item_effects as effects
import movement_rules as movement

BASE = 'rogue_6_scrap_G_'


class Progress(NamedTuple):
    moves: int = 0
    events: int = 0
    battles: int = 0
    shops: int = 0
    bonus: int = 0

    def advance(self, typ, fresh, tentacle=False):
        shop = typ in movement.SHOP
        return Progress(self.moves+1, self.events+int(fresh and typ in movement.PEACE and typ!='forest_empty'),
                        self.battles+int(fresh and typ in movement.BATTLE), self.shops+int(fresh and shop),
                        self.bonus+(4 if tentacle and shop else 0))


def green_percent(funds):
    if funds is None or funds >= 45:
        return 100
    if funds >= 30:
        return 80
    if funds >= 15:
        return 50
    return 20


class Portfolio:
    def __init__(self, raw, options, resource=None):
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
        resource = resource or {}
        cash = resource.get('originium')
        self.cash = cash if resource.get('originiumKnown', True) is True and type(cash) is int and 0<=cash<=999 else None
        self.complete = resource.get('inventoryKnown', True) is True and not self.unknown
        manual = resource.get('saleValue')
        self.manual = manual if not self.complete and type(manual) is int and 0<=manual<=99999 else None
        self.can_scale = self.cash is not None and (self.complete or self.manual is not None)
        options = options if isinstance(options,dict) else {}
        self.prefer = options.get('prefer') is True
        def num(k):
            x = options.get(k,0)
            return x if type(x) is int and 0 <= x <= 99 else 0
        self.hypothesis = {'09':4*num('picked'), '07':num('picked'),
                           '04':3*num('recruits'), '03':num('reveals')}

    def projected(self, progress):
        # Apply only the deterministic changes used by the first-shop preview.
        delta = {'02':2*progress.battles,'17':6*progress.battles,'10':-2*progress.moves,
                 '15':2*progress.events,'18':10*progress.shops}
        return {k:[max(0,min(999,v+delta.get(k,0))) for v in vs] for k,vs in self.prices.items()}

    def green_budget(self, progress, gross=None):
        if self.complete:
            value = gross if gross is not None else sum(map(sum,self.projected(progress).values()))
        else:
            value = self.manual
        funds = self.cash + value + progress.bonus if self.can_scale else None
        return dict(funds=funds, percent=green_percent(funds), cash=self.cash, saleValue=value,
                    bonus=progress.bonus, manual=self.manual is not None)

    def estimate(self, steps, nodes, current, detail=True):
        seen = {current}
        progress = Progress()
        shop = None
        for s in steps:
            if s['kind']=='reenter':
                continue
            nid = s['node']
            n = nodes.get(nid) or {}
            t = n.get('type') if (n.get('revealed') and n.get('confirmed')
                                 and n.get('existsConfirmed') is not False) else None
            fresh = nid not in seen and n.get('completionStatus')=='not-started' and not n.get('completed')
            progress = progress.advance(t, fresh, s.get('itemId')=='rogue_6_scrap_M_10')
            seen.add(nid)
            if not fresh:
                continue
            if t in movement.SHOP:
                shop=nid
                break
        if not detail and not shop:
            return 0
        prices = self.projected(progress)
        bonus = progress.bonus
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
        result = dict(shop=shop,initial=self.total,estimate=gross,delta=gross-self.total,
                    bonus=bonus,comparison=comparison,scenarioGain=extra,lines=lines,
                    missing=sum(self.unknown.values()),notes=notes,prefer=self.prefer)
        if shop and nodes[shop]['type']=='shop_green':
            result['greenBudget'] = self.green_budget(progress, gross)
        return result
