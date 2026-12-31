"""Interpret only known inventory instances. The server independently validates each edit."""
import json
from pathlib import Path
from savefile import Save, require

BASE = Path(__file__).resolve().parent
def read(name):
    return json.loads((BASE/'data'/f'{name}.json').read_text(encoding='utf-8-sig'))

RULES = read('rules')
GEMS, SUMMONS = RULES['gems'], RULES['summons']
FUSION = read('synthesis')
POOL = frozenset(FUSION['pool'])
for _key,_rule in GEMS.items():
    _rule['ordinary'] = _rule['main'] in POOL and not _rule['requires']
    _rule['legacy'] = int(_key) in FUSION['legacy']
    _rule['flexible'] = (int(_key) in FUSION['targets'] or _rule['legacy']
                         or _rule['mix'] or int(_key) in FUSION['special'])
    _rule['locked'] = not _rule['ordinary'] and not _rule['flexible']
    if _rule['flexible']:
        # Preserve original drop levels. Custom pairs use the full-level shell.
        if not _rule['drop']:
            _rule['min']=15
            _rule['second']=[]
        _native=set(_rule['second'])
        _rule['synthesis']=sorted(POOL-_native)
        _rule['second'].extend(_rule['synthesis'])
VARIANTS = read('summon_variants')
ITEMS, CHARS, MASTERY = read('items'), read('characters'), read('overmastery')
EFFECTS = {e['id']: e for e in MASTERY['effects']}
STARS = {v:int(k) for k,v in MASTERY['flagsByStar'].items()}
EMPTY = 0x887AE0B0
CLIENT = {**RULES, 'fusion':FUSION, 'blessings':read('blessings'), 'variants':VARIANTS, 'pools':read('pools'), 'effects':MASTERY['effects'], 'descriptions':read('descriptions')}

def swappable(rule):
    return rule['ordinary'] and rule['flexible']

def gem_valid(rule, second, lv):
    return (rule['min'] <= lv <= rule['max']
            and (lv == 15 or second not in rule.get('synthesis', ()))
            and second in (rule['second'] or [EMPTY]))

def summon_valid(rule, vals):
    main,lv,bonus,step = vals
    return lv in rule['main'].get(str(main),()) and step in rule['bonus'].get(str(bonus),())

def mastery_valid(vals):
    return (len(vals)==8 and len(set(vals[::2]))==4 and
            all(e in EFFECTS and str(star) in EFFECTS[e]['valuesByStar']
                for e,star in zip(vals[::2],vals[1::2])))

def lane(unit):
    return 120_000_000 + (unit-30_000)*100

class Editor:
    def __init__(self, data):
        s = self.save = Save(data)
        self.rows = {k:{} for k in ('gems','summons','items','mastery')}
        held = {s.get(8001,u) for u in s.fields[8001] if s.get(8002,u)==1}
        self.gem_index = {}
        for u in s.fields[8001]:
            key = s.get(8001,u)
            if str(key) in GEMS:
                require(key not in self.gem_index, '因子图鉴含重复编号。')
                if s.get(8002,u) in (0,1):
                    self.gem_index[key] = u
        self.targets = sorted((k for k in FUSION['targets'] if k in self.gem_index),
                              key=lambda k:k not in held)
        g = s.get
        def add(kind,u,vals,**fields):
            self.rows[kind][u] = dict(u=u, v=vals, **fields)
        owners = {}
        confirmed = False
        for u in sorted(s.fields[1301]):
            h = str(g(1301,u))
            if h not in CHARS or not (g(1305,u) & 1):
                continue
            ch = CHARS[h]
            for pos,iid in enumerate(s.values(1403,u)):
                if iid:
                    owners.setdefault(iid,[]).append(f"{ch['name']} · {pos+1} 号位")
            lv = g(1308,u)
            if lv < ch['minLevel'] or lv>100:
                continue
            raw = [(g(1606,j),g(1607,j)) for j in range(u*1000,u*1000+4)]
            vals = [v for e,mask in raw for v in (e, STARS.get(mask,0))]
            empty = all(e==EMPTY and mask==0 for e,mask in raw)
            if not empty and not mastery_valid(vals):
                continue
            confirmed |= not empty
            add('mastery',u,[] if empty else vals,name=ch['name'],lv=lv)
        if not confirmed:
            for row in self.rows['mastery'].values():
                row['warning']='尚未检测到已完成的上限突破。请先在游戏中完成任一角色的一次突破。'
        ids=set()
        for u in sorted(s.fields[2702]):
            iid = g(2702,u)
            if not 30000<=u<35000 or not iid:
                continue
            require(iid not in ids,'检测到重复的因子实例编号。')
            ids.add(iid)
            key,lv = g(2703,u),g(2704,u)
            r = GEMS.get(str(key))
            if not r:
                continue
            l = lane(u)
            main,second = g(1701,l),g(1701,l+1)
            warning = ''
            if r['hidden'] or r['unique']:
                warning = '特殊或唯一因子保留原状。'
            elif r['locked']:
                warning = '特殊因子的固定组合不可修改。'
            elif (not (r['drop'] or r.get('synthesis')) or r['main']!=main or not gem_valid(r,second,lv)
                  or g(1702,l)!=lv or g(1702,l+1)!=lv or key not in held):
                warning = '这枚因子的原有组合、等级或图鉴状态无法从掉落与合成规则确认。'
            elif not r['ordinary'] and r['min']==r['max'] and len(r['second'])<=1:
                warning = '这枚因子的词条和等级固定。'
            add('gems',u,[key,second,lv],iid=iid,owner='、'.join(owners.get(iid,[])),
                main=main,swap=r['ordinary'] and not warning,warning=warning)
        equipped = s.values(1451,0)
        ids.clear()
        for u in sorted(s.fields[1456]):
            iid = g(1456,u)
            if not 0<=u<1000 or not iid:
                continue
            require(iid not in ids,'检测到重复的召唤石实例编号。')
            ids.add(iid)
            h = g(1457,u)
            rule = SUMMONS.get(str(h))
            if not rule:
                continue
            main,bonus = s.values(1458,u)
            lv,step = s.values(1459,u)
            vals = [main,lv,bonus,step]
            warning = ''
            variants = [] if rule['fixed'] else VARIANTS.get(str(h),[])
            if rule['fixed']:
                warning = '这颗召唤石的技能与加护由游戏固定。'
            elif not rule['drop'] or not summon_valid(rule,vals):
                warning = '当前组合不在该召唤石的掉落表中。'
            add('summons',u,vals,key=h,iid=iid,warning=warning,variants=variants,
                owner=f'召唤栏 · {equipped.index(iid)+1} 号位' if iid in equipped else '')
        ids.clear()
        vacant = []
        for u in sorted(s.fields[1801]):
            h = g(1801,u)
            item = ITEMS.get(str(h))
            if h == EMPTY and not any(g(f,u) for f in (1802,1803,1804,1807)):
                vacant.append(u)
            if item:
                require(h not in ids,'发现重复的道具堆叠。')
                ids.add(h)
                missing = not g(1804,u)
                if missing and any(g(f,u) for f in (1802,1803,1807)):
                    continue
                add('items',u,[g(1802,u)],key=h,missing=missing,**item)
        for h,item in ITEMS.items():
            if int(h) not in ids and vacant:
                add('items',vacant.pop(0),[0],key=int(h),missing=True,**item)
        # The item table contains display-only entries for these counters.
        for field,name,cap in ((1104,'金币',99_999_999),(1112,'历练点数（MSP）',9_999_999)):
            add('items',-field,[g(field,0)],name=name,code=f'WALLET_{field}',category=100,max=cap)

        from blessing import inspect_blessings
        inspect_blessings(self)

    def public(self):
        from addgear import catalog, capacity
        return {'targets':self.targets,'catalog':dict(catalog(self),blessings=self.blessing_targets),'capacity':dict(capacity(self),blessings=self.blessing_capacity),'rows':{k:list(v.values()) for k,v in self.rows.items()}}

    def plan(self, edits):
        require(type(edits) is list and 1<=len(edits)<=6700,'请选择要修改的记录。')
        changes,seen = {},set()
        additions,blessings=[],[]
        for edit in edits:
            require(type(edit) is dict and set(edit)=={'kind','u','v'},'修改格式错误。')
            kind,u,v=edit['kind'],edit['u'],edit['v']
            require(isinstance(kind,str) and type(u) is int and type(v) is list
                    and all(type(i) is int for i in v),'数据类型无效。')
            require((kind,u) not in seen,'存在重复记录。')
            seen.add((kind,u))
            if u<0 and kind in ('gems','summons'):
                additions.append(edit)
                continue
            if kind=='blessings':
                blessings.append(edit)
                continue
            row = self.rows.get(kind,{}).get(u)
            require(row and not row.get('warning'),'此记录不在可编辑范围。')
            require(row['v']!=v,'存在无变化的记录。')
            if kind=='items':
                require(len(v)==1 and 0<=v[0]<=row['max'],'道具数量超出范围。')
                if row['category']==100:
                    changes[-u,0] = tuple(v)
                    continue
                if row['missing']:
                    if (1805,0) not in changes:
                        counter = self.save.get(1805,0)
                        require(all(self.save.get(1804,i)<=counter for i in self.save.fields[1804]),
                                '道具实例计数异常。')
                    else:
                        counter, = changes[1805,0]
                    require(counter < 0x7fffffff,'道具实例编号已满。')
                    changes[1805,0] = changes[1804,u] = (counter+1,)
                    changes[1803,u] = (4 if row['category'] in (5,6,9,13) else 12,)
                    changes[1801,u] = (row['key'],)
                changes[1802,u] = tuple(v)
            elif kind=='gems':
                key,second,lv = v
                require(key==row['v'][0] or row['swap'] and key in self.targets,
                        '特殊主技能不能替换，通用主技能须有对应的Ⅴ＋模板。')
                r = GEMS[str(key)]
                require(gem_valid(r,second,lv),'副技能或等级不符合该模板的组合规则。')
                changes[2703,u] = (key,)
                if key != row['v'][0]:
                    index = self.gem_index[key]
                    if self.save.get(8002,index) == 0:
                        changes[8002,index] = (1,)
                changes[2704,u] = (lv,)
                for i,h in enumerate((r['main'],second)):
                    changes[1701,lane(u)+i] = (h,)
                    changes[1702,lane(u)+i] = (lv,)
            elif kind=='summons':
                require(len(v) in (4,5),'召唤石数据不完整。')
                target = v[4] if len(v)==5 else row['key']
                if len(v)==5:
                    require(target!=row['key'] and target in row['variants'],'无法切换到该召唤石版本。')
                    changes[1457,u]=(target,)
                    from addgear import _summon_index
                    index=_summon_index(self.save).get(target)
                    require(index is not None,'无法确认召唤石图鉴条目。')
                    if not self.save.get(1453,index):
                        changes[1453,index]=(1,)
                require(summon_valid(SUMMONS[str(target)],v[:4]),'该召唤石无法获得此技能、等级或加护。')
                changes[1458,u] = tuple(v[:4:2])
                changes[1459,u] = tuple(v[1:4:2])
            elif kind=='mastery':
                require(mastery_valid(v),'请选择四个不同的有效突破条目及各自可用的数值。')
                for j,(h,star) in enumerate(zip(v[::2],v[1::2])):
                    changes[1606,u*1000+j] = (h,)
                    changes[1607,u*1000+j] = (MASTERY['flagsByStar'][str(star)],)
        if additions:
            from addgear import plan_additions
            plan_additions(self,additions,changes)
        if blessings:
            from blessing import plan_blessings
            plan_blessings(self,blessings,changes)
        return changes

    def render(self, edits):
        return self.save.build(self.plan(edits))
