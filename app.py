"""Run locally with: uv run app.py"""
import argparse
import base64
import json
import pathlib
import sqlite3
import tempfile
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast
from urllib.parse import parse_qs, urlsplit

import core
import dictionaries

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
DATA.mkdir(exist_ok=True)
DB=DATA/"jmdict.sqlite"
LOCK=threading.Lock()

MAX_BODY=100_000_000

class Handler(BaseHTTPRequestHandler):
    @property
    def local_hosts(self):
        port = cast(ThreadingHTTPServer, self.server).server_port
        return {f'127.0.0.1:{port}', f'localhost:{port}'}
    def send(self, data, status=200, mime="application/json; charset=utf-8", filename=None):
        if mime.startswith("application/json"): data=json.dumps(data,ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        if filename: self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers(); self.wfile.write(data)
    def valid_host(self):
        return self.headers.get('Host', '') in self.local_hosts
    def do_GET(self):
        if not self.valid_host(): return self.send({"error":"Invalid host."},403)
        path=urlsplit(self.path).path
        if path=="/": return self.send((ROOT/"index.html").read_bytes(),mime="text/html; charset=utf-8")
        if path=="/api/status":
            language = self.language()
            if language not in dictionaries.SOURCES:
                return self.send({'error':'Unsupported language.'}, 400)
            with LOCK:
                status = dictionaries.status(DATA, language)
            return self.send(status)
        self.send({"error":"Not found."},404)
    def language(self):
        return parse_qs(urlsplit(self.path).query).get('language', ['ja'])[0]
    def body(self):
        n=int(self.headers.get("Content-Length","0"))
        if n<0 or n>MAX_BODY: raise ValueError("File or request is too large (100 MB encoded maximum).")
        return self.rfile.read(n)
    def do_POST(self):
        if not self.valid_host() or self.headers.get("X-Hon-Local")!="1":
            return self.send({"error":"Local app requests only."},403)
        origin=self.headers.get("Origin")
        if origin and origin not in {f'http://{host}' for host in self.local_hosts}:
            return self.send({"error":"Invalid origin."},403)
        try:
            path=urlsplit(self.path).path
            language = self.language()
            if language not in dictionaries.SOURCES:
                raise ValueError('Unsupported language.')
            if path=="/api/dictionary":
                blob=self.body()
                target = parse_qs(urlsplit(self.path).query).get('target', ['eng'])[0]
                with LOCK:
                    if blob.startswith(b'PK'):
                        count = dictionaries.import_yomitan(blob, DATA, language, target)
                    else:
                        count = core.import_dictionary(blob, DB, language)
                return self.send({'count': count})
            req=json.loads(self.body())
            if path=='/api/dictionary/manage':
                with LOCK:
                    dictionaries.manage(DATA, language, req['id'], req['action'])
                return self.send({'ok':True})
            if path=="/api/mine":
                blob=base64.b64decode(req["data"],validate=True)
                name=pathlib.Path(req["filename"]).name
                sentences=core.extract(blob,name,language)
                if not sentences: raise ValueError("No sentences found. Check file format and encoding.")
                known=core.known_list(req.get("known",""))
                with LOCK, dictionaries.open_dictionaries(DATA, language) as sources:
                    cards=core.mine(sentences, sources, None, known, name,
                                    max(1, int(req.get('min_count', 1))), req.get('parts_of_speech'))
                return self.send({"cards":cards,"sentences":len(sentences),"known":len(known)})
            if path=="/api/lookup":
                word = core.norm(req['word'])
                if not word or len(word) > 256:
                    raise ValueError('Enter a dictionary term of 1–256 characters.')
                with LOCK, dictionaries.open_dictionaries(DATA, language) as sources:
                    matches=core.lookup(sources,word)
                return self.send({"matches":matches[:30]})
            if path=="/api/export":
                cards=req["cards"]; langs=req["languages"]
                if not cards or not langs: raise ValueError("Select at least one card and language.")
                raw_max = req.get("max_sentence")
                max_sentence = None if raw_max in (None, "", 0) else int(raw_max)
                if max_sentence is not None and max_sentence < 1:
                    raise ValueError("Sentence limit must be a positive number.")
                if req.get("format")=="tsv":
                    return self.send(core.export_tsv(cards,langs,max_sentence),mime="text/tab-separated-values; charset=utf-8",filename="hon-deck.tsv")
                with tempfile.TemporaryDirectory() as t:
                    target=pathlib.Path(t)/"deck.apkg"
                    core.export_apkg(cards,langs,req.get("deck_name","Hon Miner").strip()[:120] or "Hon Miner",target,max_sentence)
                    return self.send(target.read_bytes(),mime="application/octet-stream",filename="hon-deck.apkg")
            return self.send({"error":"Unknown request."},404)
        except (KeyError,TypeError,ValueError,UnicodeError,core.ET.ParseError,core.zipfile.BadZipFile,OSError,EOFError,sqlite3.Error) as e:
            return self.send({"error":str(e)},400)
        except Exception as e:
            traceback.print_exc()
            return self.send({"error":f"{type(e).__name__}: {e}"},500)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    opts=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",opts.port),Handler)
    url=f"http://127.0.0.1:{server.server_port}"
    print(f"Hon Miner — {url}\nKeep this window open. Press Ctrl+C to stop.",flush=True)
    if not opts.no_browser: threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
