import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import storage


class PathTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.steam = self.root/'Steam'
        self.lib = self.root/'游戏 库'
        self.game = self.lib/'steamapps/common/Granblue Fantasy Relink'
        self.game.mkdir(parents=True)
        (self.game/'data.i').write_bytes(b'valid')
        for target in (patch.object(storage,'ROOT',self.root),
                       patch.object(storage,'INDEX_HASH',storage.digest(b'valid')),
                       patch.object(storage,'steam_roots',return_value=[self.steam]),
                       patch.dict(os.environ)):
            target.start()
            self.addCleanup(target.stop)
        os.environ.pop('GBFR_PATH',None)

    def library(self,subdir,key):
        dest = self.steam/subdir/'libraryfolders.vdf'
        dest.parent.mkdir(parents=True)
        path = str(self.lib).replace('\\','\\\\')
        dest.write_text(f'"libraryfolders"\n{{\n\t"{key}"\t"{path}"\n}}',encoding='utf-8')

    def test_modern_library(self):
        self.library('steamapps','path')
        self.assertTrue(storage.version_ok())
        (self.game/'data.i').write_bytes(b'other')
        self.assertFalse(storage.version_ok())

    def test_legacy_config_and_manifest(self):
        self.library('config','1')
        self.game.rename(self.game.with_name('Custom'))
        manifest = self.lib/'steamapps/appmanifest_881020.acf'
        manifest.write_text('"installdir" "Custom"')
        self.assertTrue(storage.version_ok())

    def test_override_priority(self):
        self.assertFalse(storage.version_ok())
        (self.root/'game-path.txt').write_text(f'"{self.game}"\n',encoding='utf-8-sig')
        self.assertTrue(storage.version_ok())
        os.environ['GBFR_PATH']='relative'
        self.assertFalse(storage.version_ok())

    def test_ambiguous(self):
        self.library('steamapps','path')
        other = self.steam/'steamapps/common'/self.game.name
        other.mkdir(parents=True)
        (other/'data.i').write_bytes(b'other')
        self.assertFalse(storage.version_ok())
        os.environ['GBFR_PATH']=str(self.game)
        self.assertTrue(storage.version_ok())
