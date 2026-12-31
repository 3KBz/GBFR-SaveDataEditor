"""Self-contained Windows launcher. The UI and API are confined to this loopback session."""
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import webbrowser

from editor import BASE, CLIENT
from storage import Storage, ROOT, game_running, require

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()

class Session:
    def __init__(self,files):
        self.files = files
        self.live = None
        self.prefix = '/'+secrets.token_urlsafe(24)+'/'
        self.lock = threading.Lock()
        self.last = time.monotonic()
        self.alive = True
        self.assets = {name:((BASE/'ui'/name).read_bytes(),mime) for name,mime in
                       [('index.html','text/html'),('app.js','text/javascript'),('theme.css','text/css'),
                        ('game.ico','image/x-icon'),('cinzel-decorative-bold.woff2','font/woff2')]}
        self.assets['rules'] = (encode(CLIENT),'application/json')

    def call(self,op,body):
        store = self.files
        if op=='ping':
            return dict(running=game_running(),slots=store.slots())
        if op=='load':
            self.live=None
            data=store.load(body['slot'])
            if body.get('live'):
                from live import Relink,Snapshot
                with Relink() as game:
                    self.live=Snapshot(store,game)
                data.update(self.live.public())
            return data
        if op=='live':
            require(self.live and body.get('token')==self.live.disk,'请重新连接游戏。')
            return self.live.commit(store,body)
        if op in ('apply','export'):
            require(not self.live,'实时数据不可用于覆盖磁盘。')
        if op in ('export','apply'):
            return store.commit(body['token'],body['edits'],op=='apply')
        if op=='backup':
            require(store.path and body.get('slot')==store.path.name,'请重新选择存档。')
            dest=store.snapshot()
            return dict(path=str(dest),backups=store.backups())
        if op=='restore':
            return store.restore(body['token'],body['name'])
        if op=='open':
            require(body['dir'] in ('exports','backups'))
            path=store.root/body['dir']
            if path.is_dir():
                os.startfile(path)
            return {}
        if op=='quit':
            self.alive = False
            return {}
        raise ValueError('未知操作。')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,data,status=200,mime='application/json'):
        self.send_response(status)
        charset='; charset=utf-8' if mime.startswith('text/') or mime=='application/json' else ''
        self.send_header('Content-Type',mime+charset)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve(self,post):
        ctx = self.server.ctx
        host = f'127.0.0.1:{self.server.server_port}'
        if self.path=='/favicon.ico' and not post and self.headers.get('Host')==host:
            return self.reply(self.server.ctx.assets['game.ico'][0],mime='image/x-icon')
        if self.headers.get('Host')!=host or not self.path.startswith(ctx.prefix):
            return self.reply(b'{}',404)
        op = self.path[len(ctx.prefix):] or 'index.html'
        if not post:
            if op not in ctx.assets:
                return self.reply(b'{}',404)
            data,mime=ctx.assets[op]
            return self.reply(data,mime=mime)
        if (self.headers.get('Origin')!='http://'+host or
                self.headers.get('Content-Type')!='application/json'):
            return self.reply(b'{}',403)
        try:
            length = int(self.headers.get('Content-Length',0))
            require(0<length<=1024*1024)
            body = json.loads(self.rfile.read(length))
            require(type(body) is dict)
            with ctx.lock:
                ctx.last=time.monotonic()
                result=ctx.call(op,body)
            return self.reply(encode(result))
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as ex:
            message = str(ex) if isinstance(ex,(ValueError,OSError)) else '存档结构或请求无效，无法完成此操作。'
            if not isinstance(ex,ValueError):
                logging.exception('Operation %s failed',op)
            self.reply(encode(dict(error=message)),400)

    def do_GET(self):
        self.serve(False)
    def do_POST(self):
        self.serve(True)

def server(files):
    httpd = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    httpd.daemon_threads = False
    httpd.ctx = Session(files)
    return httpd,f'http://127.0.0.1:{httpd.server_port}{httpd.ctx.prefix}'

def self_test():
    """Check the packaged UI and slot discovery without any personal files."""
    from tempfile import TemporaryDirectory
    from urllib.request import build_opener, ProxyHandler, Request
    with TemporaryDirectory() as folder:
        root=Path(folder)
        source=root/'SaveGames'
        source.mkdir()
        with server(Storage(root,source))[0] as srv:
            url=f'http://127.0.0.1:{srv.server_port}'
            opener=build_opener(ProxyHandler({}))
            def request(op,data=None):
                req=Request(url+srv.ctx.prefix+op,None if data is None else encode(data),
                            {'Content-Type':'application/json','Origin':url})
                with opener.open(req,timeout=20) as response:
                    return response.read()
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                require(b'Granblue Fantasy: Relink' in request('') and b'boot();' in request('app.js'))
                require(request('game.ico').startswith(b'\x00\x00\x01\x00'))
                require(request('cinzel-decorative-bold.woff2').startswith(b'wOF2'))
                require(json.loads(request('rules'))['gems'])
                require(json.loads(request('ping',{}))['slots']==[])
                for slot in ('SaveData2.dat','SaveData4.dat','SaveData1.dat.bak'):
                    (source/slot).touch()
                require(json.loads(request('ping',{}))['slots']==['SaveData2.dat'])
            finally:
                srv.shutdown()

def run():
    if '--self-test' in sys.argv:
        return self_test()
    httpd,url = server(Storage())
    httpd.timeout = 1
    edge = Path(os.environ.get('ProgramFiles(x86)') or os.environ['ProgramFiles'])/'Microsoft/Edge/Application/msedge.exe'
    with httpd:
        if edge.is_file():
            subprocess.Popen([str(edge),'--app='+url,'--window-size=1390,900','--no-first-run'])
        else:
            require(webbrowser.open(url),'无法打开本机浏览器。')
        while httpd.ctx.alive and time.monotonic()-httpd.ctx.last<240:
            httpd.handle_request()

if __name__=='__main__':
    try:
        logging.basicConfig(handlers=[logging.FileHandler(ROOT/'editor.log',encoding='utf8',delay=True)],
                            level=logging.ERROR)
        run()
    except Exception as e:
        logging.exception('Startup failed')
        if '--self-test' in sys.argv:
            sys.exit(1)
        ctypes.windll.user32.MessageBoxW(None,str(e),'Granblue Fantasy: Relink',0x10)
