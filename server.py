#!/usr/bin/env python3
"""
ThemePark Companion - controlepaneel server.

Eentje voor alles:
  /                      de publieke website (index.html, style.css, img/, ...)
  /panel                 het besloten controlepaneel (wachtwoord: sleutel in .panel-key)
  /api/update.json       versie + berichtenbron voor de mods (via het paneel te beheren)
  /api/ping|data|broadcast|save-update   beheer (X-Key header)
  /api/report|stream     voor de mods van spelers (rapporteren + broadcasts ophalen)

Draaien:  python3 server.py  (standaard poort 8080, sleutel wordt automatisch gemaakt)
"""
import json
import os
import secrets
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(ROOT, ".panel-key")
UPDATE_FILE = os.path.join(ROOT, "api", "update.json")
PORT = int(os.environ.get("TP_PANEL_PORT", "8080"))

# --- admin sleutel: maak eenmalig en toon hem ---------------------------------
if not os.path.exists(KEY_FILE):
    with open(KEY_FILE, "w") as f:
        f.write(secrets.token_hex(8))
with open(KEY_FILE) as f:
    ADMIN_KEY = f.read().strip()
print(f"PANEL KEY (jouw wachtwoord voor /panel): {ADMIN_KEY}")

# --- state ---------------------------------------------------------------------
LOCK = threading.Lock()
PLAYERS = {}      # name -> {version, server, rides, open, events, last, lastStream}
EVENTS = []       # {time, player, text} - meest recente eerst (max 300)
BROADCASTS = []   # {id, text, time}   - live verstuurd, memory-only historie
NEXT_ID = 1


def admin(handler):
    return handler.headers.get("X-Key", "") == ADMIN_KEY


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass  # stil

    # ---------- helpers ----------
    def _json(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def _serve_panel(self):
        path = os.path.join(ROOT, "panel.html")
        try:
            data = open(path, "rb").read()
        except FileNotFoundError:
            self.send_error(404, "panel.html ontbreekt")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---------- GET ----------
    def do_GET(self):
        global NEXT_ID
        route, query = self.path.split("?", 1) if "?" in self.path else (self.path, "")

        if route == "/panel":
            return self._serve_panel()

        if route == "/api/ping":
            return self._json({"ok": admin(self)})

        if route == "/api/stream":  # mods: nieuwe broadcasts ophalen
            args = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            player = args.get("player", "?")
            since = int(args.get("since", "0") or 0)
            now = time.time()
            with LOCK:
                rec = PLAYERS.setdefault(player, {})
                rec["last"] = now
                msgs = [{"id": b["id"], "text": b["text"]}
                        for b in BROADCASTS if b["id"] > since]
            return self._json({"messages": msgs})

        if route == "/api/data":
            if not admin(self):
                return self._json({"ok": False, "error": "onjuiste sleutel"}, 401)
            now = time.time()
            with LOCK:
                for name, rec in PLAYERS.items():
                    rec["online"] = now - rec.get("last", 0) < 90
                players = {k: {kk: vv for kk, vv in v.items() if kk != "events"}
                           for k, v in PLAYERS.items()}
            try:
                update = json.load(open(UPDATE_FILE, encoding="utf-8"))
            except Exception:
                update = {}
            return self._json({"players": players, "events": EVENTS[:120],
                               "broadcasts": list(reversed(BROADCASTS[-30:])), "update": update})

        return super().do_GET()  # statische website

    # ---------- POST ----------
    def do_POST(self):
        global NEXT_ID, EVENTS, BROADCASTS
        body = self._body()

        if self.path == "/api/report":  # van de mod
            name = str(body.get("player", "?"))[:32]
            events = body.get("events") or []
            with LOCK:
                PLAYERS[name] = {
                    "version": str(body.get("version", "?")),
                    "server": str(body.get("server", "?")),
                    "rides": int(body.get("rides", 0)),
                    "open": int(body.get("open", 0)),
                    "last": time.time(),
                    "events": events,
                }
                known = {(e.get("player"), e.get("text")) for e in EVENTS}
                for text in events[-8:]:
                    if (name, text) not in known:
                        EVENTS.insert(0, {"time": time.strftime("%H:%M:%S"),
                                          "player": name, "text": str(text)[:120]})
                del EVENTS[400:]
            return self._json({"ok": True})

        if self.path in ("/api/broadcast", "/api/save-update") and not admin(self):
            return self._json({"ok": False, "error": "onjuiste sleutel"}, 401)

        if self.path == "/api/broadcast" and admin(self):
            text = str(body.get("text", "")).strip()[:200]
            if not text:
                return self._json({"ok": False, "error": "leeg bericht"}, 400)
            with LOCK:
                b = {"id": NEXT_ID, "text": text, "time": time.strftime("%H:%M:%S")}
                NEXT_ID += 1
                BROADCASTS.append(b)
            print(f"[broadcast #{b['id']}] {text}")
            return self._json({"ok": True, "id": b["id"]})

        if self.path == "/api/save-update" and admin(self):
            doc = {
                "latest": str(body.get("latest", "1.0.0")).strip(),
                "url": str(body.get("url", "")).strip(),
                "notes": str(body.get("notes", "")).strip(),
                "messages": body.get("messages") or [],
            }
            os.makedirs(os.path.dirname(UPDATE_FILE), exist_ok=True)
            with open(UPDATE_FILE, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=2)
            print(f"[update.json] opgeslagen (latest={doc['latest']}, {len(doc['messages'])} berichten)")
            return self._json({"ok": True})

        return self._json({"ok": False, "error": "onbekend endpoint"}, 404)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Website      : http://0.0.0.0:{PORT}/")
    print(f"Controlepaneel: http://0.0.0.0:{PORT}/panel  (sleutel: {ADMIN_KEY})")
    server.serve_forever()
