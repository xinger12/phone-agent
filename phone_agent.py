#!/usr/bin/env python3
# phone_agent.py - Xiaoxun phone control agent for Termux (root required)
# Endpoints (all need header X-Token):
#   GET  /health /screenshot /ui /current /apps
#   POST /tap /swipe /key /launch /text /shell
import json, os, secrets, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8977
TOKEN_FILE = os.path.expanduser("~/.phone_agent_token")

def load_token():
    if os.path.exists(TOKEN_FILE):
        return open(TOKEN_FILE).read().strip()
    t = secrets.token_hex(16)
    with open(TOKEN_FILE, "w") as f:
        f.write(t)
    os.chmod(TOKEN_FILE, 0o600)
    return t

TOKEN = load_token()

def su(cmd, timeout=30):
    r = subprocess.run(["su", "-c", cmd], capture_output=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _auth(self):
        return self.headers.get("X-Token") == TOKEN
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _bin(self, data, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n == 0:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}
    def do_GET(self):
        if not self._auth():
            return self._json({"ok": False, "error": "auth"}, 403)
        try:
            if self.path == "/health":
                rc, out, _ = su("id -u")
                return self._json({"ok": True, "root_uid": out.decode().strip()})
            if self.path == "/screenshot":
                su("screencap -p /data/local/tmp/_agent_shot.png", 30)
                rc, out, err = su("cat /data/local/tmp/_agent_shot.png", 30)
                if rc != 0 or not out:
                    return self._json({"ok": False, "error": err.decode()[:200]}, 500)
                return self._bin(out, "image/png")
            if self.path == "/ui":
                su("uiautomator dump /data/local/tmp/_agent_ui.xml", 30)
                rc, out, err = su("cat /data/local/tmp/_agent_ui.xml", 30)
                if rc != 0:
                    return self._json({"ok": False, "error": err.decode()[:200]}, 500)
                return self._bin(out, "application/xml")
            if self.path == "/current":
                rc, out, _ = su("dumpsys window windows | grep -E 'mCurrentFocus|mFocusedApp' | head -4")
                return self._json({"ok": True, "focus": out.decode(errors="replace")})
            if self.path == "/apps":
                rc, out, _ = su("pm list packages -3")
                pkgs = [l.replace("package:", "") for l in out.decode().splitlines() if l.startswith("package:")]
                return self._json({"ok": True, "apps": pkgs})
            return self._json({"ok": False, "error": "not found"}, 404)
        except Exception as e:
            return self._json({"ok": False, "error": str(e)[:200]}, 500)
    def do_POST(self):
        if not self._auth():
            return self._json({"ok": False, "error": "auth"}, 403)
        b = self._body()
        try:
            if self.path == "/tap":
                rc, _, err = su("input tap %d %d" % (int(b["x"]), int(b["y"])))
            elif self.path == "/swipe":
                rc, _, err = su("input swipe %d %d %d %d %d" % (int(b["x1"]), int(b["y1"]), int(b["x2"]), int(b["y2"]), int(b.get("ms", 300))))
            elif self.path == "/key":
                rc, _, err = su("input keyevent %d" % int(b["code"]))
            elif self.path == "/launch":
                pkg = str(b["pkg"]).replace("'", "").replace(";", "").replace(" ", "")
                rc, _, err = su("monkey -p %s -c android.intent.category.LAUNCHER 1" % pkg)
            elif self.path == "/text":
                text = str(b["text"])
                try:
                    r = subprocess.run(["termux-clipboard-set"], input=text.encode(), capture_output=True, timeout=10)
                    clip_ok = r.returncode == 0
                except Exception:
                    clip_ok = False
                if clip_ok:
                    rc, _, err = su("input keyevent 279")
                else:
                    safe = text.replace(" ", "%s").replace("'", "")
                    rc, _, err = su("input text %s" % safe)
            elif self.path == "/shell":
                rc, out, err = su(str(b["cmd"]), 60)
                return self._json({"ok": rc == 0, "rc": rc, "out": out.decode(errors="replace")[:8000], "err": err.decode(errors="replace")[:500]})
            else:
                return self._json({"ok": False, "error": "not found"}, 404)
            return self._json({"ok": rc == 0, "rc": rc, "err": err.decode(errors="replace")[:300]})
        except Exception as e:
            return self._json({"ok": False, "error": str(e)[:200]}, 500)

if __name__ == "__main__":
    print("PHONE_AGENT_TOKEN=" + TOKEN, flush=True)
    print("listening on 0.0.0.0:%d" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
