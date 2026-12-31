"""Simulated record edits. No process is opened by these tests."""
from unittest import TestCase
from unittest.mock import patch
from live import Relink,Snapshot
import struct

class LiveRecord(TestCase):
    def setUp(self):
        self.game=Relink(True)
        self.game.h=None
        self.data=bytearray(struct.pack('<6I',1,44,3,4,5,6))
        self.game._read=lambda p,n:bytes(self.data[p:p+n])
        self.record=(0,bytes(self.data),{(1457,0):(0,1),(1458,0):(8,2),(1459,0):(16,2)},[])
        self.calls=0
    def write(self,h,p,b,n,w):
        self.calls+=1
        self.data[p:p+n]=b
        w._obj.value=n
        return True
    def test_template_and_roll(self):
        with patch('live.api',return_value=self.write):
            self.game.apply_record(self.record,{(1457,0):(7,),(1458,0):(8,9),(1459,0):(10,11)})
        self.assertEqual(struct.unpack('<6I',self.data),(7,44,8,9,10,11))
        self.assertEqual(self.calls,1)
    def test_changed_record(self):
        self.data[0]=0
        with patch('live.api',return_value=self.write),self.assertRaises(ValueError):
            self.game.apply_record(self.record,{(1457,0):(7,)})
        self.assertEqual(self.calls,0)
    def test_new_instance(self):
        with patch('live.api',return_value=self.write),self.assertRaises(ValueError):
            self.game.apply_record(self.record,{(1805,0):(7,)})
        self.assertEqual(self.calls,0)
    def test_read_only(self):
        self.game.edit=False
        with patch('live.api',return_value=self.write),self.assertRaises(ValueError):
            self.game.apply_record(self.record,{(1457,0):(7,)})
        self.assertEqual(self.calls,0)
    def test_money(self):
        with patch('live.api',return_value=self.write):
            self.game.apply_record((4,bytes(self.data[4:8]),{(1104,0):(0,1)},[]),{(1104,0):(45,)})
        self.assertEqual(struct.unpack('<6I',self.data),(1,45,3,4,5,6))
    def test_no_automatic_backup(self):
        from unittest.mock import Mock
        from time import monotonic
        store=Mock()
        snap=Snapshot.__new__(Snapshot)
        snap.pid=1
        snap.table=2
        snap.wallet=3
        snap.token=snap.disk='test'
        snap.created=monotonic()
        snap.editor=Mock()
        snap.editor.plan.return_value={(1104,0):(2,)}
        snap.records={('items',-1104):(4,b'',{(1104,0):(0,1)},[])}
        with patch('live.Relink') as relink:
            proc=relink.return_value.__enter__.return_value
            proc.pid=1
            proc.table=2
            proc.wallet.return_value=(3,1,1)
            snap.commit(store,dict(offline=True,live='test',edits=[dict(kind='items',u=-1104,v=[2])]))
            proc.apply_record.assert_called_once()
        store.snapshot.assert_not_called()

    def test_missing_confirmation(self):
        snap=Snapshot.__new__(Snapshot)
        snap.token='local'
        with self.assertRaises(ValueError):
            snap.commit(None,{'live':'local'})

