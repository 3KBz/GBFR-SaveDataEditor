"""Only exercise the bundled tables and an in-memory copy of the initial backup."""
from pathlib import Path
import unittest

from editor import Editor, GEMS, gem_valid, FUSION, POOL


class SynthesisTests(unittest.TestCase):
    def test_synthesis_pool(self):
        outputs = [g for g in GEMS.values() if g.get('synthesis')]
        self.assertEqual(len(POOL),80)
        self.assertEqual(len(FUSION['special']),92)
        self.assertEqual({GEMS[str(k)]['main'] for k in FUSION['targets']},POOL)
        for g in outputs:
            self.assertEqual(set(g['second']),POOL)
            self.assertTrue(all(gem_valid(g,h,15) for h in POOL))
            for secondary in g['synthesis']:
                self.assertTrue(gem_valid(g, secondary, 15))
                self.assertFalse(gem_valid(g, secondary, 14))
        cap = next(g for g in outputs if g['name'] == '伤害上限Ⅴ＋')
        pursuit = next(g for g in outputs if g['name'] == '追击Ⅴ＋')
        self.assertTrue(gem_valid(cap, pursuit['main'], 15))
        self.assertTrue(gem_valid(GEMS['1753920028'], 2809291152, 15))

    def test_unlock_roundtrip(self):
        path = next((Path(__file__).resolve().parents[1] / 'backups').glob(
            'initial-*/SaveGames/SaveData1.dat'), None)
        if not path:
            self.skipTest('No initial backup available')
        e = Editor(path.read_bytes())
        row = next(r for r in e.rows['gems'].values() if r['swap'] and not r['warning'])
        target = next(k for k in e.targets if not GEMS[str(k)]['drop']
                      and not e.save.get(8002, e.gem_index[k]))
        vals = [target, GEMS[str(target)]['synthesis'][0], 15]
        result = Editor(e.render([dict(kind='gems', u=row['u'], v=vals)]))
        self.assertEqual(result.save.get(8002, e.gem_index[target]), 1)
        self.assertEqual(e.save.get(8002, e.gem_index[target]), 0)
        new = result.rows['gems'][row['u']]
        self.assertFalse(new['warning'])
        self.assertEqual(new['v'], vals)

    def test_all_double_skills_and_special_locks(self):
        path=next(Path(__file__).resolve().parents[1].glob('backups/initial-*/SaveGames/SaveData1.dat'),None)
        if not path:self.skipTest('No initial backup available')
        e=Editor(path.read_bytes())
        self.assertEqual(len(e.targets),80)
        edits=[dict(kind='gems',u=-i,v=[h,GEMS[str(h)]['main'],15]) for i,h in enumerate(e.targets,1)]
        special=next(r for r in e.rows['gems'].values() if not r['warning'] and not r['swap'])
        sub=next(h for h in POOL if h!=special['v'][1])
        edits.append(dict(kind='gems',u=special['u'],v=[special['v'][0],sub,15]))
        out=Editor(e.render(edits))
        added=[r for u,r in out.rows['gems'].items() if u not in e.rows['gems']]
        self.assertEqual({r['main'] for r in added},POOL)
        for r in added:
            self.assertFalse(r['warning'])
            self.assertEqual(r['main'],r['v'][1])
        self.assertEqual(out.rows['gems'][special['u']]['v'],edits[-1]['v'])
        blocked=next(r for r in e.rows['gems'].values() if GEMS[str(r['v'][0])]['locked'])
        for row in (special,blocked):
            with self.assertRaises(ValueError):
                e.plan([dict(edits[0],u=row['u'])])
        for t in FUSION['targets']:
            g=GEMS[str(t)]
            self.assertFalse(gem_valid(g,special['main'],15))
            self.assertTrue(all(gem_valid(g,sub,15) for sub in POOL))
