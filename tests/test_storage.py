"""All replacement paths point to a disposable test directory."""
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from storage import Storage, ROOT, digest

BACKUP = next(ROOT.glob('backups/initial-*/SaveGames'),None)
@unittest.skipUnless(BACKUP,'Needs pre-edit snapshot')
class StorageSafety(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=ROOT/'research')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/'SaveGames'
        copytree(BACKUP,self.src)
        self.store = Storage(self.root,self.src)
        self.path = self.src/'SaveData1.dat'
        self.info = self.store.load(self.path.name)
        self.token = self.info['token']
        row = self.info['rows']['items'][0]
        self.edits = [dict(kind='items',u=row['u'],v=[1 if row['v'][0]!=1 else 2])]
        self.assertTrue(self.path.resolve().is_relative_to(self.root.resolve()))

    def test_running_game_blocks_deploy_and_restore(self):
        with patch('storage.game_running',return_value=True):
            with self.assertRaisesRegex(ValueError,'游戏正在运行'):
                self.store.commit(self.token,self.edits,True)
            with self.assertRaisesRegex(ValueError,'游戏正在运行'):
                self.store.restore(self.token,'initial-0')
        self.assertEqual(self.token,digest(self.path.read_bytes()))
        self.assertEqual(self.store.backups(),[])

    def test_apply_without_backup(self):
        with patch('storage.game_running',return_value=False), patch.object(
                self.store,'snapshot',side_effect=AssertionError('automatic snapshot')):
            result=self.store.commit(self.token,self.edits,True)
        self.assertEqual(result['sha256'],digest(self.path.read_bytes()))
        self.assertNotEqual(self.token,result['sha256'])
        self.assertFalse((self.root/'backups').exists())

    def test_version_mismatch(self):
        with patch('storage.version_ok',return_value=False), self.assertRaisesRegex(ValueError,'游戏索引'):
            self.store.commit(self.token,self.edits,True)
        self.assertEqual(self.token,digest(self.path.read_bytes()))

    def test_stale_source(self):
        self.path.write_bytes(b'test')
        with patch('storage.game_running',return_value=False), self.assertRaisesRegex(ValueError,'同步已更新'):
            self.store.commit(self.token,self.edits,True)
        self.assertEqual(self.path.read_bytes(),b'test')

    def test_game_started_before_replace(self):
        with patch('storage.game_running',side_effect=[False,False,True]), self.assertRaisesRegex(ValueError,'游戏正在运行'):
            self.store.commit(self.token,self.edits,True)
        self.assertEqual(self.token,digest(self.path.read_bytes()))
        self.assertFalse(list(self.src.glob('*.tmp')))

    def test_restore_hash_reject_and_atomic_roundtrip(self):
        before={p.name:digest(p.read_bytes()) for p in self.src.iterdir()}
        with patch('storage.game_running',return_value=False):
            folder=self.store.snapshot()
            self.assertTrue(folder.name.startswith("manual-"))
            self.store.commit(self.token,self.edits,True)
            after=self.store.load(self.path.name)
            self.assertEqual(self.store.backups(),[folder.name])
            self.assertEqual({f['path']:f['sha256'] for f in json.loads((folder/'sha256.json').read_bytes())},before)
            self.assertNotEqual(self.token,after['token'])
            target=folder/'SaveGames'/self.path.name
            backup=target.read_bytes()
            target.write_bytes(b'test')
            with self.assertRaisesRegex(ValueError,'SHA-256'):
                self.store.restore(after['token'],folder.name)
            self.assertEqual(after['token'],digest(self.path.read_bytes()))
            target.write_bytes(backup)
            self.store.restore(after['token'],folder.name)
            self.assertEqual(self.store.backups(),[folder.name])
            self.assertEqual(before,{p.name:digest(p.read_bytes()) for p in self.src.iterdir()})

