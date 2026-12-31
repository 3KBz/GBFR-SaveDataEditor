"""Run with PYTHONPATH=app. Integration tests only read the initial backup.

Edits, corruptions and verification are confined to in-memory byte strings.
No test opens a Steam slot, deploys an export, or invokes the game.
"""
from pathlib import Path
import unittest

from editor import (
    CHARS, Editor, EFFECTS, EMPTY, GEMS, STARS, SUMMONS,
    gem_valid, mastery_valid, summon_valid, swappable,
)
from savefile import Save


ROOT = Path(__file__).resolve().parents[1]
BACKUP = next(iter(sorted((ROOT / "backups").glob("initial-*/SaveGames/SaveData1.dat"))), None)


def change(kind, row, values):
    return {"kind": kind, "u": row["u"], "v": list(values)}


class CatalogTests(unittest.TestCase):
    def test_overmastery_discrete_values(self):
        self.assertEqual(STARS, {1 << (s - 1): s for s in range(3, 11)})
        self.assertEqual(len(EFFECTS), 23)
        for effect in EFFECTS.values():
            values = effect["valuesByStar"]
            self.assertEqual(set(values), {str(i) for i in range(3, 11)})
            expected = {
                "攻击力": [200, 300, 400, 500, 600, 700, 800, 1000],
                "HP": [400, 500, 600, 800, 1000, 1200, 1600, 2000],
            }.get(effect["name"], [2, 4, 6, 8, 10, 12, 16, 20])
            self.assertEqual([values[str(i)] for i in range(3, 11)], expected)
            self.assertEqual(effect["displayMultiplier"], 10 if effect["name"] == "昏厥值" else 1)
        self.assertEqual({v["minLevel"] for v in CHARS.values()}, {80})

    def test_overmastery_distinct_pool_entries(self):
        # A tier-one roll can repeat a label, but cannot repeat the same hash.
        ids = [k for k, v in EFFECTS.items() if v["name"] == "攻击力"]
        self.assertEqual(len(ids), 5)
        roll = [v for h in ids[:4] for v in (h, 10)]
        self.assertTrue(mastery_valid(roll))
        self.assertFalse(mastery_valid(roll[:2] + roll[:2] + roll[4:]))
        self.assertFalse(mastery_valid(roll[:6]))
        self.assertFalse(mastery_valid(roll + [ids[4], 10]))
        self.assertFalse(mastery_valid([EMPTY] + roll[1:]))
        for bad in (-1, 0, 1, 2, 11, 20, 512):
            self.assertFalse(mastery_valid(roll[:-1] + [bad]))

    def test_gem_boundaries(self):
        for k, r in GEMS.items():
            secondary = r["second"] or [EMPTY]
            self.assertEqual(r["main"] in secondary, swappable(r), k)
            for lv in (r["min"], r["max"]):
                self.assertTrue(gem_valid(r, secondary[0], lv), k)
                self.assertEqual(gem_valid(r, r["main"], lv), swappable(r) and lv==15, k)
            self.assertFalse(gem_valid(r, secondary[0], r["min"] - 1), k)
            self.assertFalse(gem_valid(r, secondary[0], r["max"] + 1), k)
            if r["second"]:
                self.assertFalse(gem_valid(r, EMPTY, r["min"]), k)
            if swappable(r):
                self.assertTrue(r["ordinary"] and r["flexible"], k)
                self.assertEqual(r["rarity"], 5)
                self.assertFalse(r["unique"] or r["hidden"] or r["requires"], k)

    def test_summon_per_stone_curves(self):
        for k, rule in SUMMONS.items():
            h, lv = next(iter(rule["main"].items()))
            b, steps = next(iter(rule["bonus"].items()))
            valid = [int(h), lv[0], int(b), steps[0]]
            self.assertTrue(summon_valid(rule, valid), k)
            for trait, levels in rule["main"].items():
                for level in range(17):
                    self.assertEqual(summon_valid(rule, [int(trait), level, *valid[2:]]),
                                     level in levels, k)
            for bonus, pool in rule["bonus"].items():
                for step in range(-1, 11):
                    self.assertEqual(summon_valid(rule, [*valid[:2], int(bonus), step]),
                                     step in pool, k)


@unittest.skipUnless(BACKUP, "Initial game backup is optional")
class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = BACKUP.read_bytes()
        cls.editor = Editor(cls.data)
        cls.s = cls.editor.save
        cls.rows = cls.editor.rows
        cls.item = next(r for r in cls.rows["items"].values() if r["v"][0] > 0)
        cls.gem = next(r for r in cls.rows["gems"].values() if r["swap"] and not r["warning"])
        cls.stone = next(r for r in cls.rows["summons"].values() if not r["warning"]
                         and len(SUMMONS[str(r["key"])]["main"]) > 1)
        cls.hero = next(r for r in cls.rows["mastery"].values() if r["v"] and not r.get("warning"))
        cls.roll = [k for pair in zip((0xC4925BD7, 0x45C65767, 0x43B7581D, 0x6CB38EF3),
                                      (3, 7, 9, 10)) for k in pair]

    def test_corrupt_or_wrong_size_rejected(self):
        with self.assertRaises(ValueError):
            Save(self.data[:-1])
        damaged = bytearray(self.data)
        damaged[self.s.entry] ^= 1
        with self.assertRaises(ValueError):
            Save(bytes(damaged))
        with self.assertRaises(ValueError):
            self.s.build({})

    def test_strict_types_stale_or_duplicate_row(self):
        row = self.item
        qty = 1 if row["v"] != [1] else 2
        valid = change("items", row, [qty])
        bad = [
            [], [valid, valid], [change("items", row, row["v"])],
            [{}], [{"kind": "items", "u": row["u"]}], [{**valid, "max": 99_999_999}],
            [{**valid, "u": True}], [{**valid, "u": -1}], [{**valid, "kind": "unknown"}],
        ]
        bad += [[change("items", row, [n])] for n in
                (True, False, None, 1.0, "1", -1, row["max"] + 1, 2**63)]
        bad += [[change("items", row, v)] for v in ([], [1, 2])]
        for edits in bad:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                self.editor.plan(edits)

    def test_zero_quantity_is_reversible_for_discovered_items(self):
        row = self.item
        empty = Editor(self.editor.render([change("items", row, [0])]))
        self.assertEqual(empty.rows["items"][row["u"]]["v"], [0])
        restored = empty.render([change("items", row, row["v"])])
        self.assertTrue(restored == self.data)

    def test_new_inventory_stacks(self):
        # Exercise both a reserved item slot and a completely empty template.
        chosen = [next(r for r in self.rows["items"].values() if r["category"] == c)
                  for c in (1, 13)]
        reset = {(field, r["u"]): (0,) for r in chosen for field in (1802,1803,1804,1807)}
        reset[1801, chosen[1]["u"]] = (EMPTY,)
        editor = Editor(self.s.build(reset))
        rows = [next(r for r in editor.rows["items"].values() if r["code"] == old["code"])
                for old in chosen]
        self.assertTrue(all(r["missing"] for r in rows))
        result = Editor(editor.render([change("items", r, [1]) for r in rows]))
        counter = self.s.get(1805, 0)
        self.assertEqual(result.save.get(1805, 0), counter + 2)
        for n, r in enumerate(rows, 1):
            u = r["u"]
            self.assertFalse(result.rows["items"][u]["missing"])
            self.assertEqual([result.save.get(f, u) for f in (1801,1802,1803,1804,1807)],
                             [r["key"], 1, 12 if n == 1 else 4, counter + n, 0])

    def test_wallet_and_vouchers(self):
        items = self.rows["items"]
        for field, cap in ((1104, 99_999_999), (1112, 9_999_999)):
            r = items[-field]
            self.assertEqual(r["max"], cap)
            self.assertEqual(self.editor.plan([change("items", r, [cap])]), {(field, 0): (cap,)})
            with self.assertRaises(ValueError):
                self.editor.plan([change("items", r, [cap + 1])])
        for code, cap in (("ITEM_21_0000", 99_999), ("ITEM_21_0001", 999)):
            r = next(r for r in items.values() if r["code"] == code)
            self.assertEqual(r["max"], cap)
            with self.assertRaises(ValueError):
                self.editor.plan([change("items", r, [cap + 1])])

    def test_forbidden_and_invalid_gems(self):
        r = self.gem
        key, second, _ = r["v"]
        rule = GEMS[str(key)]
        forbidden = next(int(k) for k, v in GEMS.items() if v["unique"] and int(k) != key)
        for values in ([key, 0, rule["max"]], [key, 0xffffffff, rule["max"]],
                       [key, second, rule["min"] - 1], [key, second, rule["max"] + 1],
                       [forbidden, second, rule["max"]]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.editor.plan([change("gems", r, values)])
        # Non-canonical alternate templates are not main-skill targets.
        missing = next((int(k) for k, v in GEMS.items()
                        if swappable(v) and int(k)!=key and int(k) not in self.editor.targets), None)
        if missing is not None:
            rule = GEMS[str(missing)]
            with self.assertRaises(ValueError):
                self.editor.plan([change("gems", r, [missing, rule["second"][0], rule["min"]])])

    def test_fixed_rows_and_foreign_summon_traits(self):
        for kind in ("gems", "summons"):
            row = next(r for r in self.rows[kind].values() if r["warning"])
            with self.assertRaises(ValueError):
                self.editor.plan([change(kind, row, [0] * len(row["v"]))])
        r = self.stone
        rule = SUMMONS[str(r["key"])]
        h, lv, b, step = r["v"]
        foreign = next(int(k) for x in SUMMONS.values() for k in x["main"]
                       if k not in rule["main"])
        for values in ([foreign, lv, b, step], [h, max(rule["main"][str(h)]) + 1, b, step],
                       [h, lv, EMPTY, step], [h, lv, b, max(rule["bonus"][str(b)]) + 1]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.editor.plan([change("summons", r, values)])

    def test_mastery_activation_and_minimum_level(self):
        hero = self.hero
        u = hero["u"]
        for key, value in ((1308, 79), (1308, 101), (1305, 0)):
            with self.subTest(key=key, value=value):
                temp = Editor(self.s.build({(key, u): (value,)}))
                self.assertNotIn(u, temp.rows["mastery"])
                with self.assertRaises(ValueError):
                    temp.plan([change("mastery", hero, self.roll)])
        for bad in (self.roll[:-1] + [2], self.roll[:-1] + [11], self.roll[:2] * 4):
            with self.assertRaises(ValueError):
                self.editor.plan([change("mastery", hero, bad)])

    def test_mastery_requires_a_previously_unlocked_roll(self):
        changes = {}
        for u, row in self.rows["mastery"].items():
            if row["v"]:
                for j in range(4):
                    changes[1606, u*1000+j] = (EMPTY,)
                    changes[1607, u*1000+j] = (0,)
        unconfirmed = Editor(self.s.build(changes))
        with self.assertRaises(ValueError):
            unconfirmed.plan([change("mastery", self.hero, self.roll)])

    def test_rejects_duplicate_instances(self):
        for key, kind in ((2702, "gems"), (1456, "summons")):
            a, b = list(self.rows[kind])[:2]
            data = self.s.build({(key, b): (self.s.get(key, a),)})
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                Editor(data)

    def test_four_categories_round_trip_and_write_scope(self):
        item, gem, stone, hero = self.item, self.gem, self.stone, self.hero
        qty = item["max"] if item["max"] != item["v"][0] else 1
        target = next(k for k in self.editor.targets if k != gem["v"][0])
        rule = GEMS[str(target)]
        sr = SUMMONS[str(stone["key"])]
        main = next(k for k in sr["main"] if int(k) != stone["v"][0])
        bonus = next(k for k in sr["bonus"] if int(k) != stone["v"][2])
        stone_vals = [int(main), max(sr["main"][main]), int(bonus), max(sr["bonus"][bonus])]
        gem_vals = [target, rule["second"][0], rule["max"]]
        edits = [change("items", item, [qty]), change("gems", gem, gem_vals),
                 change("summons", stone, stone_vals), change("mastery", hero, self.roll)]
        result = self.editor.render(edits)
        other = Editor(result)
        for edit in edits:
            self.assertEqual(other.rows[edit["kind"]][edit["u"]]["v"], edit["v"])
        self.assertEqual(self.s.data, self.data)
        self.assertEqual(len(result), len(self.data))
        # Expected addresses are independent of Editor.plan.
        gu, su = gem["u"], stone["u"]
        lane = 120000000 + (gu - 30000) * 100
        expected = {
            (1802, item["u"]): (qty,),
            (2703, gu): (target,), (2704, gu): (rule["max"],),
            (1701, lane): (rule["main"],), (1701, lane+1): (gem_vals[1],),
            (1702, lane): (rule["max"],), (1702, lane+1): (rule["max"],),
            (1458, su): (int(main), int(bonus)), (1459, su): tuple(stone_vals[1::2]),
        }
        for j in range(4):
            unit = hero["u"] * 1000 + j
            expected[1606, unit] = (self.roll[2*j],)
            expected[1607, unit] = (1 << (self.roll[2*j+1] - 1),)
        restored = bytearray(result)
        for (field, unit), values in expected.items():
            self.assertEqual(other.save.values(field, unit), values)
            pos, count = self.s.fields[field][unit]
            restored[pos:pos + count*4] = self.data[pos:pos + count*4]
        idx = self.s.entry
        restored[idx:idx+8] = self.data[idx:idx+8]
        self.assertTrue(restored == self.data, "Unrelated save bytes changed")


if __name__ == "__main__":
    unittest.main()
