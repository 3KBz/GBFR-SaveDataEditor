"""Fixed-width access to the Steam 2.1.1 gameplay FlatBuffer. Never edits in place."""
from struct import Struct, unpack_from
import xxhash

_U16, _U32, _S32, _U64 = map(Struct, ('<H', '<I', '<i', '<Q'))
_FORMATS = ('', '?', 'b', 'B', 'h', 'H', 'i', 'I', 'q', 'Q', 'f')
_SECTIONS = ((88,128),(48,160),(40,48),(56,192),(64,176),
             (104,80),(72,96),(112,144),(80,64),(96,112))
_FIELDS = {1452,1453,1454,1455,1462,1463,1465,2701,2801,2802,2803,2816,2101,2102,2103,2104,2105,2106,
           1003,1104,1112,1805,1301,1305,1308,1402,1403,1451,1456,1457,1458,1459,1460,
           1606,1607,1701,1702,1801,1802,1803,1804,1807,
           2702,2703,2704,2706,2707,8001,8002}

def require(ok, msg='存档结构与支持版本不符，已停止操作。'):
    if not ok:
        raise ValueError(msg)

class Save:
    def __init__(self, data):
        require(len(data) == 23068672, '仅支持 Steam 2.1.1 的 22 MiB 角色存档。')
        self.data = data
        u32 = lambda p: _U32.unpack_from(data, p)[0]
        u16 = lambda p: _U16.unpack_from(data, p)[0]
        start = self.start = _U64.unpack_from(data,28)[0]
        end = start + _U64.unpack_from(data,44)[0]
        require(u32(0) == 2 and u32(16) == 2 and 52 < start < end-120 < len(data)-119)
        self.table = start + _U64.unpack_from(data,end-20)[0]
        require(self.table == end-100 and _U64.unpack_from(data,end-12)[0] == 80)
        root = start + u32(start)
        require(start + 26 <= root < self.table - 48)
        vt = root - _S32.unpack_from(data,root)[0]
        require(vt >= start and u16(vt) == 26 and u16(vt+2) == 48)
        self.fields = {}
        self.types = {}
        cache = {}
        for typ in range(1,11):
            field = root + u16(vt + 4 + typ*2)
            require(root < field <= root + 44)
            vector = field + u32(field)
            require(field < vector < self.table - 4)
            count = u32(vector)
            require(vector + 4 + count*4 <= self.table)
            for p in range(vector+4, vector+4+count*4, 4):
                obj = p + u32(p)
                require(p < obj < self.table - 4)
                t = obj - _S32.unpack_from(data,obj)[0]
                layout = cache.get(t)
                if layout is None:
                    require(start <= t <= self.table-10 and u16(t) in (4,6,8,10))
                    size = (u16(t)-4)//2
                    layout = cache[t] = unpack_from(f'<{size}H',data,t+4)+(0,)*(3-size)
                k,i,v = layout
                if not k or u32(obj+k) not in _FIELDS:
                    continue
                key = u32(obj+k)
                unit = u32(obj+i) if i else 0
                require(v and self.types.setdefault(key,typ) == typ)
                vec = obj+v+u32(obj+v)
                require(obj < vec < self.table-4)
                n = u32(vec)
                require(n and vec+4+Struct('<'+_FORMATS[typ]).size*n<=self.table)
                rows = self.fields.setdefault(key,{})
                require(unit not in rows)
                rows[unit] = (vec+4,n)
        self.selector = self.get(1003,0) % 10
        self.entry = self.table + 8*self.selector
        require(self.check(data)==_U64.unpack_from(data,self.entry)[0],
                '存档校验未通过。请等游戏保存结束再读取，或检查游戏版本和备份。')

    def check(self,data):
        offset,trim = _SECTIONS[self.selector]
        return xxhash.xxh64_intdigest(memoryview(data)[self.start+offset:self.table-trim],
                                     seed=0x2F1A43EBCD)

    def values(self,key,unit):
        offset,n = self.fields[key][unit]
        return unpack_from(f'<{n}{_FORMATS[self.types[key]]}',self.data,offset)

    def get(self,key,unit):
        val, = self.values(key,unit)
        return val

    def build(self,changes):
        """changes maps (field, unit) to complete tuples. Verify all unedited bytes."""
        buf = bytearray(self.data)
        edits = []
        for (key,unit),vals in changes.items():
            pos,n = self.fields[key][unit]
            require(len(vals)==n and self.types[key] in (6,7))
            if self.values(key,unit) != vals:
                edits.append((pos,Struct(f'<{n}{_FORMATS[self.types[key]]}').pack(*vals)))
        require(edits,'没有实际变化。')
        prev = self.start
        for pos,raw in sorted(edits):
            require(prev <= pos and pos+len(raw) <= self.table)
            buf[pos:pos+len(raw)] = raw
            prev = pos+len(raw)
        _U64.pack_into(buf,self.entry,self.check(buf))
        result = bytes(buf)
        verified = Save(result)
        require(self.fields == verified.fields and self.types == verified.types)
        for field,vals in changes.items():
            require(verified.values(*field)==vals,'写入后回读不一致，已停止。')
        for pos,raw in edits+[(self.entry,b' ' * 8)]:
            buf[pos:pos+len(raw)] = self.data[pos:pos+len(raw)]
        require(buf == self.data,'发现未预期的改动，已停止。')
        return result
