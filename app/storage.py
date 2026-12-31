"""Local snapshots, exports and guarded replacements. Only target one selected main slot."""
import ctypes
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from datetime import datetime
from editor import Editor, BASE
from savefile import Save, require

ROOT = Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else BASE.parent
SAVEDIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData'/'Local')/'GBFR'/'Saved'/'SaveGames'
INDEX_HASH = '0ab16f8f1c22560e34d76795d074cddf237bd8e4a13d3ef723a9670d7a463d0b'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def stamp():
    return datetime.now().strftime('%Y%m%d-%H%M%S-%f')

def game_pid():
    class ProcessEntry(ctypes.Structure):
        _fields_ = [('size',wt.DWORD),('usage',wt.DWORD),('pid',wt.DWORD),
                    ('heap',ctypes.c_size_t),('module',wt.DWORD),('threads',wt.DWORD),
                    ('parent',wt.DWORD),('priority',wt.LONG),('flags',wt.DWORD),
                    ('name',wt.WCHAR*260)]
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    snap = kernel.CreateToolhelp32Snapshot
    snap.argtypes = [wt.DWORD,wt.DWORD]
    snap.restype = wt.HANDLE
    handle = snap(2,0)
    require(handle and handle!=ctypes.c_void_p(-1).value,'无法检查游戏状态，写入已阻止。')
    try:
        first,more = kernel.Process32FirstW,kernel.Process32NextW
        first.argtypes = more.argtypes = [wt.HANDLE,ctypes.POINTER(ProcessEntry)]
        e = ProcessEntry()
        e.size = ctypes.sizeof(e)
        ok = first(handle,ctypes.byref(e))
        require(ok,'无法读取进程列表，写入已阻止。')
        while ok:
            if e.name.casefold()=='granblue_fantasy_relink.exe':
                return e.pid
            ok = more(handle,ctypes.byref(e))
        require(ctypes.get_last_error()==18,'游戏状态不确定，写入已阻止。')
        return False
    finally:
        kernel.CloseHandle(wt.HANDLE(handle))

def game_running():
    return bool(game_pid())

def steam_roots():
    if os.name=='nt':
        import winreg
        for hive,key,value in (
            (winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam','SteamPath'),
            (winreg.HKEY_LOCAL_MACHINE,r'Software\WOW6432Node\Valve\Steam','InstallPath'),
            (winreg.HKEY_LOCAL_MACHINE,r'Software\Valve\Steam','InstallPath')):
            try:
                with winreg.OpenKey(hive,key) as handle:
                    path=winreg.QueryValueEx(handle,value)[0]
                    if isinstance(path,str) and path:
                        yield Path(os.path.expandvars(path))
            except OSError:
                continue
    for key in ('ProgramFiles(x86)','ProgramFiles'):
        if os.environ.get(key):
            yield Path(os.environ[key])/'Steam'

def vdf_pairs(file):
    try:
        content=file.read_text(encoding='utf-8-sig')
    except (OSError,UnicodeError):
        return
    for key,value in re.findall(r'(?m)^[ \t]*"([^"]+)"[ \t]+"([^"\r\n]+)"',content):
        yield key.casefold(),value.replace('\\\\','\\')

def game_index():
    # Explicit paths take priority even if invalid. Never silently check another install.
    config=ROOT/'game-path.txt'
    override=os.environ.get('GBFR_PATH')
    if override is None and config.is_file():
        override=config.read_text(encoding='utf-8-sig')
    if override is not None:
        folder=Path(os.path.expandvars(override.strip().strip('"')))
        return folder/'data.i' if folder.is_absolute() else None
    libraries={}
    for root in dict.fromkeys(steam_roots()):
        libraries[root]=None
        for subdir in ('steamapps','config'):
            for key,path in vdf_pairs(root/subdir/'libraryfolders.vdf'):
                if (key=='path' or key.isdecimal()) and Path(path).is_absolute():
                    libraries[Path(path)]=None
    found=set()
    for library in libraries:
        apps=library/'steamapps'
        manifest=dict(vdf_pairs(apps/'appmanifest_881020.acf'))
        folder=manifest.get('installdir','Granblue Fantasy Relink')
        if Path(folder).name!=folder or folder=='..':
            continue
        index=apps/'common'/folder/'data.i'
        if index.is_file():
            found.add(index.resolve())
    return next(iter(found)) if len(found)==1 else None

def version_ok():
    try:
        index=game_index()
        return index is not None and index.is_file() and digest(index.read_bytes())==INDEX_HASH
    except (OSError,ValueError,RuntimeError):
        return False

def locked_write(path, data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    require(path.read_bytes()==data,'文件回读失败。')

class Storage:
    def __init__(self,root=ROOT,src=SAVEDIR):
        self.root = root
        self.src = src
        self.path = self.editor = self.token = None

    def slots(self):
        return [p.name for p in sorted(self.src.glob('SaveData*.dat'))
                if re.fullmatch(r'SaveData[1-3]\.dat',p.name) and p.is_file() and not p.is_symlink()]

    def backups(self):
        result = []
        for p in sorted((self.root/'backups').glob('*'),reverse=True):
            if p.is_symlink() or not re.fullmatch(r'(initial|auto|manual)-[0-9-]+',p.name):
                continue
            if (p/'sha256.json').is_file() and (p/'SaveGames'/self.path.name).is_file():
                result.append(p.name)
        return sorted(result,key=lambda x:x.partition("-")[2],reverse=True)

    def load(self,name):
        require(name in self.slots(),'请先在游戏中创建角色存档。')
        path = self.src/name
        data = path.read_bytes()
        editor = Editor(data)
        self.path,self.editor,self.token = path,editor,digest(data)
        return {**editor.public(), 'slot':name, 'token':self.token,
                'time':datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
                'backups':self.backups(),'version':version_ok()}

    def check(self,token,deploy=False):
        require(self.editor and self.token==token,'读取的存档版本已过期，请重新读取。')
        require(version_ok(),'无法确认唯一的 2.1.1 版游戏索引，已停止写入。可在工具旁的 game-path.txt 中指定游戏安装目录。')
        if deploy:
            require(not game_running(),'游戏正在运行。请完全退出游戏后再应用或恢复。')
        require(self.path.name in self.slots() and digest(self.path.read_bytes())==self.token,
                '游戏或云同步已更新存档。请重新读取并核对修改。')

    def snapshot(self):
        require(self.path and self.path.name in self.slots(),'请先选择已有的存档。')
        parent=self.root/'backups'
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent,prefix='.pending-') as tmp:
            dest=Path(tmp)/'verified'
            self._copy_snapshot(dest)
            final=parent/('manual-'+stamp())
            dest.rename(final)
        return final

    def _copy_snapshot(self,dest):
        dest.mkdir()
        files = []
        for src in sorted(self.src.rglob('*')):
            require(not src.is_symlink(),'备份中遇到链接，已停止。')
            if not src.is_file():
                continue
            rel = src.relative_to(self.src)
            copy = dest/'SaveGames'/rel
            copy.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,copy)
            checksum = digest(copy.read_bytes())
            require(checksum==digest(src.read_bytes()),'备份期间存档发生变化，已停止。')
            files.append(dict(path=str(rel),size=copy.stat().st_size,sha256=checksum))
        captured={f['path']:f['sha256'] for f in files}
        require(self.path.name in captured and captured=={
            str(p.relative_to(self.src)):digest(p.read_bytes()) for p in self.src.rglob('*')
            if p.is_file() and not p.is_symlink()},'备份期间存档发生变化，请稍后重试。')
        Save((dest/'SaveGames'/self.path.name).read_bytes())
        locked_write(dest/'sha256.json',json.dumps(files,indent=2).encode())

    def replace(self,data,token):
        self.check(token,True)
        require(data!=self.editor.save.data,'目标内容与当前存档完全相同。')
        fd,tmp = tempfile.mkstemp(dir=self.src,prefix='.relink-',suffix='.tmp')
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            require(Path(tmp).read_bytes()==data,'临时文件核验失败。')
            self.check(token,True)
            os.replace(tmp,self.path)
            require(self.path.read_bytes()==data,'应用后内容变化，请检查云同步并使用备份恢复。')
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.token = None
        return dict(sha256=digest(data))

    def commit(self,token,edits,deploy=False):
        self.check(token,deploy)
        data = self.editor.render(edits)
        if deploy:
            return self.replace(data,token)
        out = self.root/'exports'/stamp()
        out.mkdir(parents=True)
        locked_write(out/self.path.name,data)
        receipt = dict(source=token,output=digest(data),changes=edits)
        locked_write(out/'changes.json',json.dumps(receipt,indent=2).encode())
        return dict(path=str(out/self.path.name),sha256=receipt['output'])

    def restore(self,token,name):
        self.check(token,True)
        require(name in self.backups(),'找不到此备份。')
        p = self.root/'backups'/name
        records = json.loads((p/'sha256.json').read_text(encoding='utf-8-sig'))
        data = (p/'SaveGames'/self.path.name).read_bytes()
        require(any(r['path']==self.path.name and r['sha256'].lower()==digest(data) for r in records),
                '备份的 SHA-256 校验未通过。')
        require(data[:16]==self.editor.save.data[:16],'备份与当前账号不匹配。')
        Save(data)
        return self.replace(data,token)
