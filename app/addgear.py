"""Add ordinary equipment in preallocated 2.1.1 Steam save slots only."""
from savefile import require


def _summons_ready(save):
    return 0 in save.fields.get(1455, {}) and save.get(1455, 0) == 1


def _summon_index(save):
    from editor import SUMMONS
    entries = {}
    if not _summons_ready(save):
        return entries
    for i in save.fields[1452]:
        key = save.get(1452, i)
        if str(key) not in SUMMONS:
            continue
        require(key not in entries, '召唤石图鉴含重复编号。')
        if save.get(1453, i) in (0, 1):
            entries[key] = i
    return entries


def catalog(editor):
    """Allow ordinary custom V+ templates and preserve character requirements."""
    from editor import GEMS, SUMMONS
    # PlayerReq is a character hash. Keep the creation list conservative for
    # saves where the corresponding character has not yet been recruited.
    s = editor.save
    active = {s.get(1301, u) for u in s.fields[1301] if s.get(1305, u) & 1}
    gems = []
    for key in editor.gem_index:
        r = GEMS[str(key)]
        if not (r['drop'] or key in editor.targets) or r['hidden'] or r['unique']:
            continue
        if r['requires'] and r['requires'] not in active:
            continue
        gems.append(key)
    stones = [key for key in _summon_index(editor.save)
              if (r := SUMMONS[str(key)])['drop'] and not r['fixed']]
    return {'gems': gems, 'summons': stones}


def _vacancies(s, kind):
    from editor import EMPTY, lane
    # The extra 100 sigil and four summon records are outside player storage.
    if kind == 'gems':
        for u in range(30000, 35000):
            if s.get(2702, u) or s.get(2703, u) != EMPTY or s.get(2704, u):
                continue
            if s.get(2706, u) != EMPTY or s.get(2707, u):
                continue
            base = lane(u)
            if all(s.get(1701, i) == EMPTY and s.get(1702, i) == 1
                   for i in (base, base + 1)):
                yield u
    elif _summons_ready(s):
        for u in range(1000):
            if s.get(1456, u) or s.get(1457, u) != EMPTY:
                continue
            if s.values(1458, u) != (EMPTY, EMPTY) or s.values(1459, u) != (-1, -1):
                continue
            if not any(s.get(k, u) for k in (1460, 1462, 1463, 1465)):
                yield u


def capacity(editor):
    return {kind: sum(1 for _ in _vacancies(editor.save, kind))
            for kind in ('gems', 'summons')}


def _allocate(s, kind, count):
    from itertools import islice
    gem = kind == 'gems'
    label = '因子' if gem else '召唤石'
    counter, instance = (2701, 2702) if gem else (1454, 1456)
    last = s.get(counter, 0)
    require(all(s.get(instance, u) <= last for u in s.fields[instance]),
            label + '实例计数器异常，无法安全新增。')
    require(last + count <= 0x7fffffff, label + '实例编号已满。')
    slots = list(islice(_vacancies(s, kind), count))
    require(len(slots) == count, label + '可用空位不足。')
    return counter, last, slots


def plan_additions(editor, edits, changes):
    """Validate the full batch before returning any new field values."""
    from editor import GEMS, SUMMONS, gem_valid, summon_valid, lane
    if not edits:
        return
    allowed = catalog(editor)
    seen = set()
    grouped = {'gems': [], 'summons': []}
    for edit in edits:
        require(type(edit) is dict and set(edit) == {'kind', 'u', 'v'}, '新增格式无效。')
        kind, u, v = edit['kind'], edit['u'], edit['v']
        require(type(kind) is str and kind in allowed and type(u) is int and u < 0
                and type(v) is list and all(type(i) is int for i in v), '新增数据类型无效。')
        require((kind, u) not in seen, '新增记录重复。')
        seen.add((kind, u))
        if kind == 'gems':
            require(len(v) == 3 and v[0] in allowed[kind], '无法新增此因子。')
            rule = GEMS[str(v[0])]
            require(gem_valid(rule, *v[1:]),
                    '副技能或等级不符合该因子的组合规则。')
        else:
            require(_summons_ready(editor.save), '请先在游戏中解锁召唤石。')
            require(len(v) == 5 and v[4] in allowed[kind], '无法新增此召唤石。')
            require(summon_valid(SUMMONS[str(v[4])], v[:4]), '所选技能、加护或数值不属于该抽取池。')
        grouped[kind].append(v)

    pending = {}
    for kind, values in grouped.items():
        if not values:
            continue
        counter, last, slots = _allocate(editor.save, kind, len(values))
        pending[counter, 0] = (last + len(values),)
        if kind == 'summons':
            index = _summon_index(editor.save)
        for iid, (u, v) in enumerate(zip(slots, values), last + 1):
            if kind == 'gems':
                key, second, level = v
                pending[2702, u] = (iid,)
                pending[2703, u] = (key,)
                pending[2704, u] = (level,)
                pending[2707, u] = (2,)
                for j, h in enumerate((GEMS[str(key)]['main'], second)):
                    pending[1701, lane(u) + j] = (h,)
                    pending[1702, lane(u) + j] = (level,)
                pending[8002, editor.gem_index[key]] = (1,)
            else:
                # Field 1460 stays at 0, as on freshly acquired summons.
                pending[1456, u] = (iid,)
                pending[1457, u] = (v[4],)
                pending[1458, u] = tuple(v[:4:2])
                pending[1459, u] = tuple(v[1:4:2])
                pending[1453, index[v[4]]] = (1,)
    require(all(k not in changes or changes[k] == val for k, val in pending.items()),
            '新增记录与其他修改冲突。')
    changes.update(pending)
