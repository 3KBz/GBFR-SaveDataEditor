"""No test writes into a game folder. Validate full stacks on backup bytes."""
import unittest
from collections import Counter
from editor import CLIENT, Editor, EMPTY
from test_rules import BACKUP

RULES=CLIENT['blessings']

def create(h,u=-1):
    t=RULES[str(h)]
    v=[h,t['main'],max(t['levels']),EMPTY,0,EMPTY,0]
    for i,sub in enumerate(t['subs']):
        v[3+2*i:5+2*i]=[sub['skills'][0],max(sub['levels'])]
    return dict(kind='blessings',u=u,v=v)

@unittest.skipUnless(BACKUP,'Needs an initial backup')
class BlessingCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Editor(BACKUP.read_bytes())
        cls.targets=cls.e.blessing_targets
        cls.key=next(h for h in cls.targets if RULES[str(h)]['code']=='ITEM_25_0131')

    def check_counts(self,e):
        ids=[]
        for key,u in e.blessing_slots.items():
            self.assertEqual(e.blessing_counts[key],e.save.get(1802,u))
            if e.blessing_counts[key]:
                ids.append(e.save.get(1804,u))
        self.assertNotIn(0,ids)
        self.assertEqual(len(ids),len(set(ids)))

    def test_every_template_and_shared_counter(self):
        e=self.e
        edits=[create(h,-i) for i,h in enumerate(self.targets,1)]
        self.assertEqual(len(edits),63)
        missing=next(r for r in e.rows['items'].values() if r.get('missing'))
        edits.append(dict(kind='items',u=missing['u'],v=[1]))
        new=Editor(e.render(edits))
        self.check_counts(new)
        self.assertEqual(e.blessing_capacity-new.blessing_capacity,63)
        self.assertEqual(new.save.get(2101,0),e.save.get(2101,0)+63)
        for u,edit in zip(e.blessing_empty,edits):
            if edit['kind']=='items':break
            self.assertEqual(new.rows['blessings'][u]['v'],edit['v'])
            self.assertFalse(new.rows['blessings'][u]['warning'])
        self.assertTrue(all(new.rows['blessings'][u]==r for u,r in e.rows['blessings'].items()))

    def test_weapon_and_inventory_change(self):
        e=self.e
        weapon=next(u for u,r in e.rows['blessings'].items() if r['owner'])
        item=next(u for u,r in e.rows['blessings'].items() if not r['owner'] and r['key']!=self.key)
        for u in (item,weapon):
            edit=create(self.key,u)
            self.assertEqual(edit['v'][3],edit['v'][5])
            new=Editor(e.render([edit]))
            self.check_counts(new)
            self.assertEqual(new.rows['blessings'][u]['v'],edit['v'])
            self.assertEqual(new.rows['blessings'][u]['iid'],e.rows['blessings'][u]['iid'])
            if u==weapon:self.assertEqual(new.blessing_counts,e.blessing_counts)

    def test_rejections(self):
        for index,value in [(0,0),(1,EMPTY),(2,19),(3,EMPTY),(4,16),(5,0),(6,15)]:
            edit=create(self.key)
            edit['v'][index]=value
            with self.assertRaises(ValueError):self.e.plan([edit])
        for h,t in RULES.items():
            if not t['drop']:
                with self.assertRaises(ValueError):self.e.plan([create(int(h))])
        with self.assertRaises(ValueError):self.e.plan([create(self.key)]*2)

