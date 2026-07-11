#!/usr/bin/env python3
"""ChipMat Discovery — static site + email waitlist collector.
Pure stdlib. Stores emails to waitlist.jsonl (append-only) + waitlist.csv.
Run:  python3 server.py [port]   (default 8080)
"""
import json, os, csv, re, time, sys, subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_INITIAL = os.path.join(HERE, "data", "demo_initial.json")
PIPELINE_DIR = os.path.join(os.path.dirname(HERE), "pipeline")
ENV_FILE = os.path.join(os.path.dirname(HERE), "secrets", ".env")
_screen_cache = {}
# make pipeline importable at module load (not just inside warm-up)
if PIPELINE_DIR not in sys.path:
    sys.path.insert(0, PIPELINE_DIR)

# ---- preload the screening pipeline ONCE (in-process, fast) ----
_GAPPER = None
_MPR = None
def _pipeline():
    global _GAPPER, _MPR
    if _GAPPER is None:
        sys.path.insert(0, PIPELINE_DIR)
        from screen import load_env, MLGapPredictor
        load_env(ENV_FILE)
        _GAPPER = MLGapPredictor()
        from mp_api.client import MPRester
        _MPR = MPRester(os.environ["MP_API_KEY"])
        print("[pipeline] gap model + MP client loaded")
    return _GAPPER, _MPR
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)
JSONL = os.path.join(DATA, "waitlist.jsonl")
CSVF = os.path.join(DATA, "waitlist.csv")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def seen_emails():
    s = set()
    if os.path.exists(JSONL):
        for line in open(JSONL):
            try: s.add(json.loads(line)["email"].lower())
            except Exception: pass
    return s

def save(rec):
    with open(JSONL, "a") as f:
        f.write(json.dumps(rec) + "\n")
    new = not os.path.exists(CSVF)
    with open(CSVF, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["email", "timestamp_iso", "ref", "ip"])
        w.writerow([rec["email"], rec["timestamp_iso"], rec.get("ref", ""), rec.get("ip", "")])

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass  # quiet

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/" or path == "/index.html":
            return self._send(200, open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if path == "/api/count":
            return self._send(200, {"count": len(seen_emails())})
        if path == "/api/results":
            if os.path.exists(DEMO_INITIAL):
                return self._send(200, json.load(open(DEMO_INITIAL)))
            return self._send(200, {"count": 0, "results": []})
        if path == "/api/presets":
            pf = os.path.join(HERE, "data", "presets.json")
            if os.path.exists(pf):
                return self._send(200, json.load(open(pf)))
            return self._send(200, {"count": 0, "results": []})
        if path == "/api/candidates":
            cf = os.path.join(HERE, "data", "candidates.json")
            if os.path.exists(cf):
                return self._send(200, json.load(open(cf)))
            return self._send(200, {"grouped": {}, "counts": {}})
        # simple admin view of collected emails (protect in production!)
        if path == "/api/list":
            recs = [json.loads(l) for l in open(JSONL)] if os.path.exists(JSONL) else []
            return self._send(200, {"total": len(recs), "emails": recs})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/screen":
            return self._do_screen()
        if self.path != "/api/waitlist":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"ok": False, "message": "bad request"})
        email = (data.get("email") or "").strip().lower()
        if not EMAIL_RE.match(email):
            return self._send(400, {"ok": False, "message": "invalid email"})
        if email in seen_emails():
            return self._send(200, {"ok": True, "message": "You're already on the list — thanks!"})
        rec = {"email": email, "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "ref": data.get("ref", ""), "ip": self.client_address[0]}
        save(rec)
        return self._send(200, {"ok": True, "message": "You're on the list!"})

    def _do_screen(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"ok": False, "message": "bad request"})
        formula = (data.get("formula") or "").strip()
        if not formula or len(formula) > 40 or not re.match(r"^[A-Za-z0-9().]+$", formula):
            return self._send(400, {"ok": False, "message": "Enter a valid chemical formula, e.g. Al2O3"})
        if formula in _screen_cache:
            return self._send(200, _screen_cache[formula])
        try:
            from quick_screen import screen_structure
            from pymatgen.core import Composition
            gapper, mpr = _pipeline()
            comp = Composition(formula)
            docs = mpr.materials.summary.search(
                formula=comp.reduced_formula,
                fields=["material_id", "structure", "band_gap", "energy_above_hull"])
            if not docs:
                rec = {"ok": False, "message": "Not found in Materials Project. The full pipeline can generate a novel structure for it — request access to run it."}
                _screen_cache[formula] = rec
                return self._send(200, rec)
            best = min(docs, key=lambda d: (d.energy_above_hull is None, d.energy_above_hull or 0))
            rec = screen_structure(best.structure, gapper, source="mp")
            rec["mp_id"] = best.material_id
            rec["gap_dft_mp_eV"] = best.band_gap
            rec["e_hull_mp"] = best.energy_above_hull
            rec["ok"] = True
            _screen_cache[formula] = rec
            return self._send(200, rec)
        except Exception as e:
            return self._send(200, {"ok": False, "message": f"error: {str(e)[:100]}"})

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"ChipMat site + waitlist on http://0.0.0.0:{port}")
    print(f"Emails -> {CSVF}", flush=True)
    # warm the gap model + MP client at startup so first user request is instant
    try:
        _pipeline()
    except Exception as e:
        print(f"[pipeline] warm-up failed (screen-your-own disabled): {e}", flush=True)
    # plain HTTPServer: matgl/torch model runs single-threaded (thread-safe)
    HTTPServer(("0.0.0.0", port), H).serve_forever()
