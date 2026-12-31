"""Offline Relink 2.1.1 gameplay data only."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from storage import game_pid, game_index, version_ok, require

kernel=c.WinDLL('kernel32',use_last_error=True)
P=c.c_void_p
N=c.c_size_t
def api(name,ret,*args):
    f=getattr(kernel,name)
    f.argtypes=args
    f.restype=ret
    return f

class Region(c.Structure):
    _fields_=[('base',P),('allocation',P),('initial',w.DWORD),('partition',w.WORD),
              ('size',N),('state',w.DWORD),('protect',w.DWORD),('kind',w.DWORD)]

class Relink:
    def __init__(self,edit=False):
        self.edit=edit

    def __enter__(self):
        self.pid=game_pid()
        require(self.pid and version_ok(),'未检测到支持版本的游戏。')
        self.h=api('OpenProcess',P,w.DWORD,w.BOOL,w.DWORD)(0x438 if self.edit else 0x410,False,self.pid)
        require(self.h,'无法读取游戏进程。')
        path=c.create_unicode_buffer(32768)
        n=w.DWORD(len(path))
        ok=api('QueryFullProcessImageNameW',w.BOOL,P,w.DWORD,w.LPWSTR,P)(self.h,0,path,c.byref(n))
        if not ok or Path(path.value).resolve()!=game_index().resolve().with_name('granblue_fantasy_relink.exe'):
            self.__exit__()
            raise ValueError('游戏位置不匹配。')
        return self

    def __exit__(self,*args):
        api('CloseHandle',w.BOOL,P)(self.h)

    def _read(self,p,n):
        buf=c.create_string_buffer(n)
        require(api('ReadProcessMemory',w.BOOL,P,P,P,N,P)(self.h,p,buf,n,None),'游戏数据已变化，请重新读取。')
        return buf.raw

    def blocks(self):
        query=api('VirtualQueryEx',N,P,P,P,N)
        r=Region()
        pos=0
        while query(self.h,pos,c.byref(r),c.sizeof(r)):
            start=r.base or 0
            pos=start+r.size
            if r.state!=4096 or r.kind!=0x20000 or r.protect!=4 or r.size<4096:continue
            if r.size!=256*1024*1024:continue
            for a in range(start,pos,4*1024*1024):
                try: yield a,self._read(a,min(pos-a,4*1024*1024+416))
                except ValueError: continue

    def wallet(self):
        found=set()
        for start,page in self.blocks():
            for off in range(64,len(page)-415,4096):
                t,count,p,value=struct.unpack_from('<QQQQ',page,off)
                if not (t and 0x10000<p<0x7fffffffffff and count==1 and value<=99999999):continue
                if struct.unpack_from('<QQQ',page,off+32)!=(t,1,p+4):continue
                indices={0:0,1:4,2:8,3:76,4:80,8:92,9:96,10:100,11:104,12:108}
                if not all(struct.unpack_from('<QQQ',page,off+j*32)==(t,1,p+d) for j,d in indices.items()):continue
                data=self._read(p,112)
                if any(data[d:d+4]!=page[off+j*32+24:off+j*32+28] for j,d in indices.items() if j not in (0,11)):continue
                self.table=start+off
                found.add((p,struct.unpack_from('<I',data)[0],struct.unpack_from('<I',data,104)[0]))
        require(len(found)==1,'无法唯一确认钱包，请载入角色并在城镇内保存后重试。')
        return found.pop()


    def apply_record(self,record,updates):
        require(self.edit,'当前为只读连接。')
        address,original,fields,guards=record
        result=bytearray(original)
        for field,values in updates.items():
            require(field in fields,'该操作还需要更新图鉴或创建实例，请退出游戏后使用存档模式。')
            offset,n=fields[field]
            require(len(values)==n)
            struct.pack_into('<'+'I'*n,result,offset,*values)
        for p,expected in guards:
            require(self._read(p,len(expected))==expected,'游戏记录发生变化，请重新读取。')
        require(self._read(address,len(original))==original,'实时数值已变化，请重新读取。')
        changes=[i for i in range(0,len(result),4) if original[i:i+4]!=result[i:i+4]]
        require(changes,'没有实际变化。')
        start,end=changes[0],changes[-1]+4
        written=N()
        new=bytes(result[start:end])
        require(api('WriteProcessMemory',w.BOOL,P,P,P,N,P)(self.h,address+start,new,len(new),c.byref(written)) and written.value==len(new),'写入失败，请重新读取。')
        require(self._read(address,len(original))==result,'余额或记录回读不符，请核对游戏。')

from editor import Editor,lane
from secrets import token_hex
from time import monotonic

def word(b,i):
    return struct.unpack_from('<I',b,i)[0]

def quad(b,i):
    return struct.unpack_from('<Q',b,i)[0]

# Offsets in the game's field registry, relative to the wallet entry.
# Reject other layouts unless both the registry pointers and instance IDs match.
LAYOUT={
    'items':(-0xb10920,5,32,[0,4,8,12,16]),
    'gems':(-0x1141f20,9,36,[28,16,24,20,32,0,4,8,12]),
    'summons':(-0x2327920,8,40,[0,4,8,16,24,32,36,28]),
}

class Snapshot:
    def __init__(self,store,g):
        self.pid=g.pid
        self.token=token_hex(20)
        self.records={}
        self.disk=store.token
        e=store.editor
        s=e.save
        base,gold,msp=g.wallet()
        self.table=g.table
        self.wallet=base
        self.updates={}
        def add(kind,u,p,raw,fields,guards):
            self.records[kind,u]=(p,raw,fields,guards)
            for field,(offset,n) in fields.items():
                vals=struct.unpack_from('<'+'I'*n,raw,offset)
                if s.values(*field)!=vals:self.updates[field]=vals
        for u,offset in [(-1104,0),(-1112,104)]:
            add('items',u,base+offset,g._read(base+offset,4),{(-u,0):(0,1)},[])
        for kind,(delta,count,size,offsets) in LAYOUT.items():
            rows=e.rows[kind]
            first=30000 if kind=='gems' else 0
            units=[u for u,r in rows.items() if u>=first and not r.get('missing')]
            if len(units)<3:continue
            length=max(units)-first+1
            reg=self.table+delta
            try:
                table=g._read(reg,length*count*32*5+0x800000)
                addr=quad(table,16)-offsets[0]
                if addr<=0 or addr%4:continue
                data=g._read(addr,length*size)
            except (ValueError,OverflowError):continue
            cursor=0
            for u in sorted(units):
                idx=u-first
                row=rows[u]
                p=addr+idx*size
                q=table.find(struct.pack('<QQ',1,p+offsets[0]),cursor)-8
                if q<0 or q+count*32>len(table):continue
                cursor=q+32
                guards=[]
                for d in offsets:
                    loc=table.find(struct.pack('<QQ',1,p+d),q,min(len(table),q+0x800000))
                    if loc<0:break
                    guards.append((reg+loc,table[loc:loc+16]))
                    q=loc+16
                if len(guards)!=count:continue
                raw=data[idx*size:(idx+1)*size]
                if kind=='items':
                    if word(raw,0)!=row['key'] or word(raw,12)!=s.get(1804,u) or word(raw,4)>row['max']:continue
                    fields={(1802,u):(4,1)}
                elif kind=='summons':
                    if word(raw,4)!=row['iid'] or word(raw,0) not in [row['key'],*row['variants']]:continue
                    fields={(1457,u):(0,1),(1458,u):(8,2),(1459,u):(16,2)}
                else:
                    if word(raw,28)!=row['iid'] or word(raw,16) not in e.gem_index:continue
                    l=lane(u)
                    fields={(2703,u):(16,1),(2704,u):(24,1),(1701,l):(0,1),(1702,l):(4,1),
                            (1701,l+1):(8,1),(1702,l+1):(12,1)}
                add(kind,u,p,raw,fields,guards)
        require(sum(1 for k,u in self.records if k=='items' and u>=0)>=3 and
                sum(1 for k,u in self.records if k=='gems')>=3,'无法匹配当前存档或游戏数据布局，请在城镇保存后重新读取。')
        # Overmastery entries have derived effect caches. Do not write these:
        # the game must recompute them itself before they can be edited live.
        # An instance number alone can occur in multiple slots.
        matched=sum(1 for (kind,u),(_,raw,_,_) in self.records.items()
                    if kind=='gems' and word(raw,16)==e.rows[kind][u]['v'][0]
                    and word(raw,8)==e.rows[kind][u]['v'][1])
        require(matched>=min(12,len(e.rows['gems'])-1),'角色装备与存档不匹配，请先在游戏内保存。')
        self.editor=Editor(s.build(self.updates)) if self.updates else e
        self.created=monotonic()

    def public(self):
        data=self.editor.public()
        data['live']=self.token
        data['rows']['mastery']=[]
        data['rows']['blessings']=[]
        data['capacity']={}
        data['catalog']={}
        unlocked={self.editor.save.get(1452,i) for i in self.editor.save.fields[1452] if self.editor.save.get(1453,i)}
        data['rows']['summons']=[dict(r,variants=[k for k in r['variants'] if k in unlocked]) for r in data['rows']['summons']]
        for kind,rows in data['rows'].items():
            for j,r in enumerate(rows):
                if (kind,r['u']) not in self.records:
                    rows[j]=dict(r,warning='实时模式未确认此实例，请使用存档模式。')
        data['targets']=[key for key in data['targets'] if self.editor.save.get(8002,self.editor.gem_index[key])]
        return data

    def commit(self,store,body):
        require(self.token and body.get('live')==self.token and body.get('offline') is True and monotonic()-self.created<600,'请重新读取游戏数据并确认离线状态。')
        edits=body['edits']
        require(type(edits)==list and len(edits)==1,'实时模式每次仅应用一条记录。')
        store.check(self.disk)
        updates=self.editor.plan(edits)
        x=edits[0]
        record=self.records.get((x['kind'],x['u']))
        require(record,'没有对应的实时记录。')
        require(all(key in record[2] for key in updates),'涉及图鉴或新实例，请使用存档模式。')
        with Relink(True) as g:
            require(g.pid==self.pid and g.wallet()[0]==self.wallet and g.table==self.table,'游戏已重启或数据位置变化。')
            store.check(self.disk)
            g.apply_record(record,updates)
        self.token=None
        return dict(verified=True)



