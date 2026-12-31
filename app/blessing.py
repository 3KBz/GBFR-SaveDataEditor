"""Wrightstones in inventory and weapon sockets, Steam 2.1.1."""
from collections import Counter
from savefile import require

def lane(u):
    return (140000000+(u-50000)*100 if u>=50000 else 130000000+(u-40000)*100)

def valid(t,v):
    from editor import EMPTY
    if not t or not t['drop'] or len(v)!=7 or v[1]!=t['main'] or v[2] not in t['levels']:
        return False
    for i in range(2):
        h,lv=v[3+2*i:5+2*i]
        if i>=len(t['subs']):
            if (h,lv)!=(EMPTY,0): return False
        else:
            pool=t['subs'][i]
            if h==t['main'] or h not in pool['skills'] or lv not in pool['levels']:
                return False
    return True

def inspect_blessings(editor):
    from editor import CLIENT, EMPTY, CHARS
    rules=CLIENT['blessings']
    s=editor.save
    g=s.get
    rows=editor.rows['blessings']={}
    slots={}
    for u in s.fields[1801]:
        key=g(1801,u)
        if str(key) in rules:
            require(key not in slots,'祝福晶石库存出现重复记录。')
            slots[key]=u
    editor.blessing_slots=slots
    editor.blessing_targets=[h for h,u in slots.items() if rules[str(h)]['drop']]
    editor.blessing_empty=[]
    counts=Counter()
    ids=set()
    owners={g(1402,u):CHARS[str(g(1301,u))]['name'] for u in s.fields[1301]
            if u in s.fields[1402] and str(g(1301,u)) in CHARS and g(1305,u)&1}
    for u in sorted(s.fields.get(2102,{}).keys() | s.fields.get(2816,{}).keys()):
        inventory=u>=50000
        if not (50000<=u<55000 or 40000<=u<40256):continue
        key=g(2102 if inventory else 2816,u)
        iid=g(2103 if inventory else 2802,u)
        if key==EMPTY:
            if inventory and not iid and not g(2104,u) and not g(2105,u) and all(
                g(1701,j)==EMPTY and g(1702,j)==0 for j in range(lane(u),lane(u)+3)):
                editor.blessing_empty.append(u)
            continue
        if inventory:
            counts[key]+=1
            require(iid and iid not in ids,'祝福晶石实例编号异常。')
            ids.add(iid)
        t=rules.get(str(key))
        if not t or not iid:continue
        v=[key]+[g(f,j) for j in range(lane(u),lane(u)+3) for f in (1701,1702)]
        warning='' if key in slots and valid(t,v) else '无法确认这组祝福的来源或等级，仅可查看。'
        owner='' if inventory else (owners.get(iid,'')+' 武器 #'+str(iid)).strip()
        rows[u]=dict(u=u,key=key,iid=iid,name=t['name'],v=v,warning=warning,owner=owner)
    editor.blessing_capacity=len(editor.blessing_empty)
    editor.blessing_counts=counts
    editor.blessing_last=max(ids,default=0)

def plan_blessings(editor,edits,changes):
    from editor import CLIENT
    s=editor.save
    g=s.get
    rules=CLIENT['blessings']
    counter=g(2101,0)
    additions=0
    delta=Counter()
    for edit in edits:
        u,v=edit['u'],edit['v']
        require(len(v)==7 and v[0] in editor.blessing_targets and valid(rules.get(str(v[0])),v),
                '该祝福类型无法获得所选技能或等级。')
        key=v[0]
        if u<0:
            require(counter>=editor.blessing_last and counter+additions<0x7fffffff,'祝福实例计数异常。')
            require(additions<editor.blessing_capacity,'祝福晶石库存已满。')
            u=editor.blessing_empty[additions]
            additions+=1
            changes[2101,0]=changes[2103,u]=(counter+additions,)
            changes[2105,u]=(2,)
            delta[key]+=1
        else:
            row=editor.rows['blessings'].get(u)
            require(row and not row['warning'] and v!=row['v'],'此祝福无法修改，或没有变化。')
            if u>=50000 and key!=row['key']:
                delta[row['key']]-=1
                delta[key]+=1
        changes[2102 if u>=50000 else 2816,u]=(key,)
        for i in range(3):
            j=lane(u)+i
            changes[1701,j]=(v[1+i*2],)
            changes[1702,j]=(v[2+i*2],)
    for key,n in delta.items():
        slot=editor.blessing_slots[key]
        qty=g(1802,slot)
        require(qty==editor.blessing_counts[key] and 0<=qty+n<=5000,'祝福数量与库存不匹配。')
        changes[1802,slot]=(qty+n,)
        if qty+n>0 and not g(1804,slot):
            require(not any(g(f,slot) for f in (1802,1803,1807)),'祝福库存状态异常。')
            last=changes.get((1805,0),(g(1805,0),))[0]
            require(max(g(1804,i) for i in s.fields[1804])<=last<0x7fffffff,'道具实例计数异常。')
            changes[1805,0]=changes[1804,slot]=(last+1,)
            changes[1803,slot]=(4,)

