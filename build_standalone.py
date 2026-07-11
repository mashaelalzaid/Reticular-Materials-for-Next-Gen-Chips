#!/usr/bin/env python3
"""Build a single self-contained HTML file that runs with a double-click (no server).

Inlines candidates.json (+presets) into index.html and shims the fetch() calls so
the galaxy, leads, stability, drawer and agent narrative all work offline.
Live single-formula /api/screen and /api/waitlist are gracefully disabled.
"""
import json, os, re

HERE = os.path.dirname(__file__)
html = open(os.path.join(HERE, "index.html")).read()
cand = json.load(open(os.path.join(HERE, "data/candidates.json")))
try:
    presets = json.load(open(os.path.join(HERE, "data/presets.json")))
except Exception:
    presets = {}

# JS shim: define embedded data + override fetch for the API routes we use.
shim = """
<script>
/* ===== EMBEDDED DATA (offline build \u2014 no backend needed) ===== */
window.__CANDIDATES__ = %s;
window.__PRESETS__ = %s;
/* Shim fetch so the existing code works unchanged offline. */
const __origFetch = window.fetch ? window.fetch.bind(window) : null;
window.fetch = function(url, opts){
  try{
    const u = (''+url);
    if(u.indexOf('/api/candidates')>=0)
      return Promise.resolve({ok:true, json:()=>Promise.resolve(window.__CANDIDATES__)});
    if(u.indexOf('/api/presets')>=0)
      return Promise.resolve({ok:true, json:()=>Promise.resolve(window.__PRESETS__)});
    if(u.indexOf('/api/waitlist')>=0)  /* no backend to store email; accept silently */
      return Promise.resolve({ok:true, json:()=>Promise.resolve({ok:true, offline:true})});
    if(u.indexOf('/api/screen')>=0)    /* live lookup needs the Python backend */
      return Promise.resolve({ok:true, json:()=>Promise.resolve({error:'Live lookup needs the full app (run server.py).'})});
  }catch(e){}
  return __origFetch ? __origFetch(url, opts) : Promise.reject('offline');
};
</script>
""" % (json.dumps(cand, default=str), json.dumps(presets, default=str))

# inject the shim right after <head> so it runs before app scripts (no regex — JSON has \u escapes)
idx = html.find("<head")
idx = html.find(">", idx) + 1
out = html[:idx] + "\n" + shim + html[idx:]

dest = os.path.join(HERE, "MaterialsBee_standalone.html")
open(dest, "w").write(out)
kb = os.path.getsize(dest) / 1024
print(f"wrote {dest}  ({kb:.0f} KB) \u2014 open it by double-clicking; no server needed.")
