"""Exercise gear creation using only in-memory copies of the initial backup."""
from unittest import TestCase, skipUnless
from unittest.mock import patch
from pathlib import Path

from addgear import catalog, capacity, plan_additions
from editor import Editor, EMPTY, GEMS, SUMMONS, lane


BACKUP = next((Path(__file__).resolve().parents[1] / 'backups').glob(
    'initial-*/SaveGames/SaveData1.dat'), None)


def gem(key, u=-1):
    r = GEMS[str(key)]
    second = (r['second'] or [EMPTY])[0]
    return {'kind': 'gems', 'u': u, 'v': [key, second, r['max']]}


def stone(key, u=-1):
    r = SUMMONS[str(key)]
    h, levels = next(iter(r['main'].items()))
    b, steps = next(iter(r['bonus'].items()))
    return {'kind': 'summons', 'u': u, 'v': [int(h), levels[-1], int(b), steps[-1], key]}


@skipUnless(BACKUP, 'needs an initial backup')
class AdditionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.editor = Editor(BACKUP.read_bytes())
        cls.catalog = catalog(cls.editor)

    def test_every_template_round_trip(self):
        e = self.editor
        before = capacity(e)
        batch = [make(key, -i) for kind, make in [('gems', gem), ('summons', stone)]
                 for i, key in enumerate(self.catalog[kind], 1)]
        out = Editor(e.render(batch))
        self.assertEqual(capacity(out), {k: n - len(self.catalog[k]) for k, n in before.items()})
        for kind, counter, bookkey, bookflag in [
                ('gems', 2701, 8001, 8002), ('summons', 1454, 1452, 1453)]:
            last = e.save.get(counter, 0)
            self.assertEqual(out.save.get(counter, 0), last + len(self.catalog[kind]))
            book = {out.save.get(bookkey, i) for i in out.save.fields[bookkey]
                    if out.save.get(bookflag, i) == 1}
            by_id = {r['iid']: r for r in out.rows[kind].values()}
            for x in batch:
                if x['kind'] != kind:
                    continue
                row = by_id[last - x['u']]
                self.assertFalse(row['owner'])
                if kind == 'gems':
                    self.assertEqual(row['v'], x['v'])
                    self.assertIn(x['v'][0], book)
                    self.assertEqual(out.save.get(2706, row['u']), EMPTY)
                    self.assertEqual(out.save.get(1702, lane(row['u']) + 1), x['v'][2])
                else:
                    self.assertEqual(row['v'] + [row['key']], x['v'])
                    self.assertIn(row['key'], book)
            for u, r in e.rows[kind].items():
                self.assertEqual(out.rows[kind][u]['v'], r['v'])

    def test_illegal_or_inferred(self):
        k = next(h for h in self.catalog['gems'] if GEMS[str(h)].get('synthesis'))
        r = GEMS[str(k)]
        fixed = next(int(h) for h, rule in SUMMONS.items() if rule['fixed'])
        unique = next(int(h) for h, rule in GEMS.items() if rule['unique'])
        bad_stone = stone(self.catalog['summons'][0])
        bad_stone['v'][3] = 99
        for bad in (stone(fixed), bad_stone, gem(unique),
                    dict(gem(k), v=[k, r['synthesis'][0], 14]),
                    dict(gem(k), v=[k, 0, r['max']]),
                    dict(gem(k), u=0), dict(gem(k), u=True), dict(gem(k), v=[])):
            pending = {}
            with self.assertRaises(ValueError):
                plan_additions(self.editor, [gem(k, -2), bad], pending)
            self.assertFalse(pending)

    def test_no_capacity(self):
        with patch('addgear._vacancies', return_value=iter(())), self.assertRaises(ValueError):
            plan_additions(self.editor, [stone(self.catalog['summons'][0])], {})

    def test_uninitialized_manager(self):
        early = Editor(self.editor.save.build({(1455, 0): (0,)}))
        for absent in (False, True):
            if absent:
                del early.save.fields[1455]
            self.assertEqual(catalog(early)['summons'], [])
            self.assertEqual(capacity(early)['summons'], 0)
            with self.assertRaises(ValueError):
                early.plan([stone(self.catalog['summons'][0])])
            self.assertTrue(early.plan([gem(self.catalog['gems'][0])]))

    def test_locked_character(self):
        e = self.editor
        key = next(k for k in self.catalog['gems'] if GEMS[str(k)]['requires'])
        hero = GEMS[str(key)]['requires']
        unit = next(u for u in e.save.fields[1301] if e.save.get(1301, u) == hero)
        locked = Editor(e.save.build({(1305, unit): (e.save.get(1305, unit) & ~1,)}))
        self.assertNotIn(key, catalog(locked)['gems'])
        with self.assertRaises(ValueError):
            plan_additions(locked, [gem(key)], {})

    def test_stale_counter(self):
        e = self.editor
        broken = Editor(e.save.build({(2701, 0): (0,)}))
        with self.assertRaises(ValueError):
            plan_additions(broken, [gem(self.catalog['gems'][0])], {})

    def test_duplicate_temporary_id(self):
        same = stone(self.catalog['summons'][0])
        with self.assertRaises(ValueError):
            plan_additions(self.editor, [same, same], {})
