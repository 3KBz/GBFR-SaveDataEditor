from test_rules import BACKUP, change
from editor import Editor, SUMMONS, VARIANTS
import unittest

class Versions(unittest.TestCase):
    def test_all_random_pairs(self):
        from editor import RULES, summon_valid
        groups = {tuple(v) for v in VARIANTS.values() if len(v)>1}
        self.assertEqual(len(groups),12)
        for pair in groups:
            left,right = (SUMMONS[str(k)] for k in pair)
            self.assertEqual(left['main'],right['main'])
            def pool(t):
                return {(RULES['bonuses'][k]['name'],RULES['bonuses'][k]['unit']) for k in t['bonus']}
            self.assertEqual(pool(left),pool(right))
            self.assertEqual(len(pool(left)),11)
            caps = []
            for key in pair:
                t = SUMMONS[str(key)]
                h,levels = next(iter(t['main'].items()))
                bonus,steps = next((b,x) for b,x in t['bonus'].items()
                                   if RULES['bonuses'][b]['name']=='能力伤害上限')
                self.assertTrue(summon_valid(t,[int(h),levels[0],int(bonus),steps[-1]]))
                caps.append(max(RULES['bonuses'][bonus]['values'][str(i)] for i in steps))
            self.assertEqual(max(caps),120)
            self.assertIn(min(caps),(50,100))

    def test_templates(self):
        for source, targets in VARIANTS.items():
            for key in targets:
                t = SUMMONS[str(key)]
                self.assertTrue(t['drop'] and not t['fixed'])
                for k in ('name','rarity'):
                    self.assertEqual(t[k], SUMMONS[source][k])

    @unittest.skipUnless(BACKUP,'requires backup')
    def test_rolan(self):
        e = Editor(BACKUP.read_bytes())
        row = e.rows['summons'][96]
        for target,bonus,step in [(677927028,3583394500,2),(261648089,3463497098,9)]:
            v = row['v'][:2]+[bonus,step]
            for bad in (v,v+[0],v[:3]+[99,target]):
                with self.assertRaises(ValueError):
                    e.plan([change('summons',row,bad)])
            e = Editor(e.render([change('summons',row,v+[target])]))
            updated = e.rows['summons'][96]
            self.assertEqual((updated['key'],updated['v'],updated['iid'],updated['warning']),
                             (target,v,row['iid'],''))
            row = updated

