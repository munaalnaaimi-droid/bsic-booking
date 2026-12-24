#!/usr/bin/env python3
"""Builds the GitHub web app of «منصة حجوزات مركز البريمي للعلوم والابتكار».

Usage: python3 tools/sync.py <raw_dir> <live_index.html> <repo_dir>

<raw_dir> holds the platform database exported with the claude-artifacts tools (as_file),
one JSON object per line with "id" and "data":
  bookings.jsonl  registrations.jsonl  extHidden.jsonl  archive.jsonl  settings.jsonl  cache_ext.jsonl

It writes <repo_dir>/data.json (personal data removed) and <repo_dir>/index.html
(the live platform page + a read-only data layer + install support).
Exit code 0 = ok, 1 = a check failed (nothing should be committed).
"""
import json, os, re, sys, datetime

PHONE_KEYS = {"phone", "contact", "tel", "mobile", "whatsapp", "attachUrl"}
DIGITS = re.compile(r"(?<!\d)(?:\+?968[\s-]?)?\d[\d\s-]{6,}\d(?!\d)")
PLATFORM_URL = "https://claude.ai/artifact/TZ3zEP9zqrdNbpSe43uj5e"
EXT_ID = "bsicAppExtCacheView0000000000"
PLACEHOLDER_SHEET = "https://docs.google.com/spreadsheets/d/" + EXT_ID + "/edit"


def read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            data = d.get("data")
            if not isinstance(data, dict):
                continue
            rid = d.get("id") or data.get("id")
            out.append({**data, "id": rid})
    return out


def scrub_text(v):
    return DIGITS.sub("—", v) if isinstance(v, str) else v


def clean_doc(d):
    d = {k: v for k, v in d.items() if k not in PHONE_KEYS}
    for k in ("notes", "autoNote", "rejectReason", "name", "program", "org"):
        if k in d:
            d[k] = scrub_text(d[k])
    return d


def build_data(raw):
    bookings = [clean_doc(b) for b in read_jsonl(os.path.join(raw, "bookings.jsonl"))]
    regs = [clean_doc(r) for r in read_jsonl(os.path.join(raw, "registrations.jsonl"))]
    hidden = [{"id": h["id"], "hidden": True} for h in read_jsonl(os.path.join(raw, "extHidden.jsonl"))]
    archive = read_jsonl(os.path.join(raw, "archive.jsonl"))
    archive = [clean_doc(a) for a in archive]
    s = read_jsonl(os.path.join(raw, "settings.jsonl"))
    if not s:
        raise SystemExit("settings.jsonl is empty")
    settings = s[0]
    settings.pop("id", None)
    for k in ("admins", "sheetUrl"):
        settings.pop(k, None)
    settings["sheetUrl"] = ""
    settings["autoBook"] = False
    settings["extSheetUrl"] = PLACEHOLDER_SHEET
    ext = read_jsonl(os.path.join(raw, "cache_ext.jsonl"))
    ext = ext[0] if ext else {"rows": []}
    ext = {"id": EXT_ID, "at": ext.get("at"), "sig": ext.get("sig"), "rows": [clean_doc(r) for r in ext.get("rows", [])]}
    data = {
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "collections": {"bookings": bookings, "registrations": regs, "extHidden": hidden, "archive": archive},
        "docs": {"config/settings": settings, "cache/ext": ext},
    }
    text = json.dumps(data, ensure_ascii=False)
    # safety: no phone-like numbers, no Google sheet ids, no e-mails
    left = [m.group(0) for m in re.finditer(r"(?<![\d.:-])(?:968)?[79]\d{7}(?![\d.:-])", text)]
    if left:
        raise SystemExit(f"phone-like numbers left in data: {len(left)}")
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
        raise SystemExit("an e-mail address is left in data")
    return data


SHIM = r"""
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#d7262b">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="حجوزات المركز">
<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icons/icon-192.png">
<style>
/* read-only web app: editing stays on the original platform */
#nav a[data-v="book"], #nav a[data-v="sms"], #nav a[data-v="settings"], #sheetAlert, #statusLine, [data-exdel], [data-exedit], #exEditBg{display:none!important}
.ro-bar{max-width:1240px;margin:10px auto 0;padding:0 24px;display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap;font-size:13px;color:var(--ink-2)}
.ro-bar .ro-in{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:#fff;border:1px solid var(--line);border-radius:999px;padding:6px 14px}
.ro-bar b{color:var(--crimson)}
.ro-bar a,.ro-bar button{font-family:inherit;font-weight:800;font-size:13px;border:0;border-radius:999px;padding:6px 14px;cursor:pointer;text-decoration:none}
.ro-bar a{background:var(--crimson);color:#fff}
.ro-bar button{background:var(--gold);color:var(--ink)}
body.display .ro-bar{display:none}
</style>
<script>
/* Read-only data layer: serves the platform's own data API from data.json (refreshed every hour on GitHub). */
(function(){
  var DATA=null, AT="", subs=[], RO={code:"read_only"};
  function load(){ return fetch("data.json?t="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
    .then(function(d){ var changed = d.generatedAt!==AT; DATA=d; AT=d.generatedAt; window.BSIC_DATA_AT=AT; showAt(); return changed; }); }
  var first = load().catch(function(){ DATA={collections:{},docs:{}}; return false; });
  function cmp(a,op,b){ switch(op){ case "==":return a===b; case "!=":return a!==b; case ">=":return a>=b; case "<=":return a<=b; case ">":return a>b; case "<":return a<b;
    case "in":return (b||[]).indexOf(a)>=0; case "array-contains":return Array.isArray(a)&&a.indexOf(b)>=0; default:return true; } }
  function dsnap(id,x){ return {id:id, exists:!!x, data:function(){ return x?JSON.parse(JSON.stringify(x)):undefined; }}; }
  function rows(name){ return ((DATA&&DATA.collections&&DATA.collections[name])||[]); }
  function query(name,f,lim){
    function run(){ var L=rows(name).filter(function(x){ return f.every(function(c){ return cmp(x[c[0]],c[1],c[2]); }); }); if(lim) L=L.slice(0,lim);
      var docs=L.map(function(x){ return dsnap(x.id,x); }); return {docs:docs, size:docs.length, empty:!docs.length, metadata:{fromCache:false}, forEach:function(cb){ docs.forEach(cb); }}; }
    return {
      where:function(a,op,b){ return query(name,f.concat([[a,op,b]]),lim); },
      orderBy:function(){ return query(name,f,lim); },
      limit:function(n){ return query(name,f,n); },
      get:function(){ return first.then(run); },
      onSnapshot:function(cb,err){ var s={fire:function(){ try{ cb(run()); }catch(e){ if(err) err(e); } }}; subs.push(s); first.then(s.fire); return function(){ subs=subs.filter(function(x){return x!==s;}); }; },
      doc:function(id){ return docRef(name+"/"+id); },
      add:function(){ return Promise.reject(RO); }
    };
  }
  function docRef(path){
    var i=path.lastIndexOf("/"), col=path.slice(0,i), id=path.slice(i+1);
    function run(){ var d=DATA&&DATA.docs&&DATA.docs[path]; if(!d){ d=rows(col).filter(function(x){ return x.id===id; })[0]; } return dsnap(id,d); }
    return { id:id,
      get:function(){ return first.then(run); },
      onSnapshot:function(cb,err){ var s={fire:function(){ try{ cb(run()); }catch(e){ if(err) err(e); } }}; subs.push(s); first.then(s.fire); return function(){ subs=subs.filter(function(x){return x!==s;}); }; },
      set:function(){ return Promise.reject(RO); }, update:function(){ return Promise.reject(RO); }, delete:function(){ return Promise.reject(RO); } };
  }
  var db={ collection:function(n){ return query(n,[],0); }, doc:docRef,
    batch:function(){ return {set:function(){},update:function(){},delete:function(){},commit:function(){ return Promise.reject(RO); }}; } };
  var user={ can:function(){ return Promise.resolve(false); }, isOwner:function(){ return Promise.resolve(true); },
    me:function(){ return Promise.resolve({name:"",email:"",canEdit:false}); }, canEdit:function(){ return Promise.resolve(false); } };
  window.claude={ use:function(n){ if(n==="db") return Promise.resolve(db); if(n==="user") return Promise.resolve(user); return Promise.reject({code:"unavailable"}); } };
  function refresh(){ load().then(function(ch){ if(ch) subs.slice().forEach(function(s){ s.fire(); }); }).catch(function(){}); }
  setInterval(function(){ if(!document.hidden) refresh(); }, 5*60*1000);
  document.addEventListener("visibilitychange", function(){ if(!document.hidden) refresh(); });
  function showAt(){ var el=document.getElementById("roAt"); if(!el||!AT) return; var d=new Date(AT);
    el.textContent = d.toLocaleString("ar-OM",{day:"numeric",month:"long",hour:"numeric",minute:"2-digit"}); }
  window.addEventListener("DOMContentLoaded", function(){
    var sl=document.getElementById("statusLine"); if(!sl) return;
    var bar=document.createElement("div"); bar.className="ro-bar";
    bar.innerHTML='<div class="ro-in"><b>●</b> نسخة التطبيق للعرض · آخر تحديث للبيانات: <span id="roAt">…</span></div>'+
      '<div class="ro-in" style="padding:4px"><button type="button" id="roRefresh">تحديث الآن</button><a href="__PLATFORM__" target="_blank" rel="noopener">الحجز والتعديل من المنصة</a></div>';
    sl.parentNode.insertBefore(bar, sl.nextSibling); showAt();
    document.getElementById("roRefresh").onclick=function(){ refresh(); if(typeof toast==="function") toast("جارٍ تحديث البيانات"); };
  });
  if("serviceWorker" in navigator) window.addEventListener("load", function(){ navigator.serviceWorker.register("sw.js").catch(function(){}); });
})();
</script>
""".replace("__PLATFORM__", PLATFORM_URL)

REPLACEMENTS = [
    # status line text
    ('"متصل للعرض فقط · لا تملك صلاحية تعديل الحجوزات."', '"تطبيق العرض · البيانات تُحدَّث تلقائياً من المنصة كل ساعة."'),
    # write attempts
    ('toast("لا تملك صلاحية التعديل على هذه المنصة",true)', 'toast("التعديل والحجز من المنصة الأصلية فقط",true)'),
]


def build_index(live, repo):
    html = open(live, encoding="utf-8").read()
    if "<head>" not in html or "</head>" not in html:
        raise SystemExit("live page has no <head>")
    for a, b in REPLACEMENTS:
        if a not in html:
            raise SystemExit(f"text to replace not found: {a[:40]}")
        html = html.replace(a, b)
    # the shim must run before the page's own scripts
    html = html.replace("<head>", "<head>" + SHIM, 1)
    # nothing that points at the private Google sheets
    if re.search(r"docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]{20,}", html):
        raise SystemExit("a Google sheet link is inside the page")
    open(os.path.join(repo, "index.html"), "w", encoding="utf-8").write(html)
    # staff screen: same page, never the owner view, so it always stays on the display screens
    staff = html.replace("isOwner:function(){ return Promise.resolve(true); }", "isOwner:function(){ return Promise.resolve(false); }", 1)
    staff = staff.replace('href="manifest.webmanifest"', 'href="staff.webmanifest"', 1)
    if staff.count("Promise.resolve(false); }, me:") < 1 and "isOwner:function(){ return Promise.resolve(false); }" not in staff:
        raise SystemExit("staff page: owner switch not found")
    staff = staff.replace("<head>", "<head><script>if(!/^#(display|extview)/.test(location.hash)) history.replaceState(null,'','#display');window.addEventListener('hashchange',function(){ if(!/^#(display|extview)/.test(location.hash)) location.replace('#display'); });</script>", 1)
    open(os.path.join(repo, "staff.html"), "w", encoding="utf-8").write(staff)


def main():
    if len(sys.argv) != 4:
        print(__doc__); sys.exit(1)
    raw, live, repo = sys.argv[1:]
    data = build_data(raw)
    new = json.dumps(data, ensure_ascii=False, indent=0)
    path = os.path.join(repo, "data.json")
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    def body(t):
        try: d = json.loads(t); d.pop("generatedAt", None); return json.dumps(d, ensure_ascii=False, sort_keys=True)
        except Exception: return ""
    data_changed = body(old) != body(new)
    if data_changed:
        open(path, "w", encoding="utf-8").write(new)
    build_index(live, repo)
    c = data["collections"]
    print(json.dumps({"data_changed": data_changed, "bookings": len(c["bookings"]), "registrations": len(c["registrations"]),
                      "ext": len(data["docs"]["cache/ext"]["rows"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
