"""Render listings.json and a self-contained navigable index.html."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .filters import scan_qualifications

# Fingerprints seen in the previous render, so we can badge "NEW" rows.
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quant Internships — Summer 2027</title>
<style>
  :root { --bg:#0f1115; --card:#181b22; --fg:#e6e6e6; --muted:#8a92a6;
          --accent:#4f9dff; --new:#2ec16b; --border:#262a33; }
  * { box-sizing:border-box; }
  body { margin:0; font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;
         background:var(--bg); color:var(--fg); }
  header { padding:20px 24px; border-bottom:1px solid var(--border);
           position:sticky; top:0; background:var(--bg); z-index:5; }
  h1 { margin:0 0 6px; font-size:20px; }
  .stats { color:var(--muted); font-size:13px; }
  .controls { margin-top:12px; display:flex; gap:12px; flex-wrap:wrap; align-items:center; }
  input[type=search] { flex:1; min-width:200px; padding:8px 12px; border-radius:8px;
    border:1px solid var(--border); background:var(--card); color:var(--fg); }
  label { color:var(--muted); font-size:13px; user-select:none; cursor:pointer; }
  main { padding:16px 24px 48px; }
  .company { margin:22px 0 8px; font-size:15px; color:var(--accent); font-weight:600; }
  .row { display:grid; grid-template-columns:2fr 1.4fr 1fr auto; gap:12px;
    align-items:center; padding:10px 14px; background:var(--card);
    border:1px solid var(--border); border-radius:10px; margin-bottom:6px; }
  .title { font-weight:500; }
  .badge { display:inline-block; margin-left:8px; font-size:10px; font-weight:700;
    color:#04210f; background:var(--new); padding:1px 6px; border-radius:6px; vertical-align:middle; }
  .loc,.date { color:var(--muted); font-size:13px; }
  a.apply { text-decoration:none; background:var(--accent); color:#031228;
    padding:7px 14px; border-radius:8px; font-weight:600; font-size:13px; white-space:nowrap; }
  a.apply:hover { filter:brightness(1.1); }
  .inactive { opacity:.5; }
  footer { padding:16px 24px 40px; color:var(--muted); font-size:12px;
    border-top:1px solid var(--border); }
  footer .err { color:#ff6b6b; }
  .empty { color:var(--muted); padding:24px 0; }
  .warnchip { display:inline-block; margin-left:8px; font-size:10px; font-weight:700;
    color:#241f12; background:#e9c46a; padding:1px 6px; border-radius:6px; vertical-align:middle; cursor:help; }
  section#warnsection { padding:0 24px; }
  .warnbox { margin:16px 0 0; border:1px solid #5a4a1e; background:#241f12;
    border-radius:10px; padding:12px 14px; }
  .warnbox h2 { margin:0 0 8px; font-size:14px; color:#e9c46a; }
  .warnbox .wrow { font-size:13px; padding:3px 0; color:#d8cfa8; }
  .warnbox .wrow em { color:#e9c46a; font-style:normal; }
  .warnbox a { color:#e9c46a; }
  @media (max-width:640px){ .row{grid-template-columns:1fr; } }
</style>
</head>
<body>
<header>
  <h1>Quant Internships — Summer 2027</h1>
  <div class="stats" id="stats"></div>
  <div class="controls">
    <input type="search" id="q" placeholder="Filter by company, role, location…">
    <label><input type="checkbox" id="newonly"> New only</label>
    <label><input type="checkbox" id="warnonly"> Warnings only</label>
    <label><input type="checkbox" id="showclosed"> Include closed</label>
  </div>
</header>
<section id="warnsection"></section>
<main id="list"></main>
<footer id="footer"></footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);
const listEl = document.getElementById('list');
const warnEl = document.getElementById('warnsection');
const statsEl = document.getElementById('stats');
const footEl = document.getElementById('footer');
const q = document.getElementById('q');
const newonly = document.getElementById('newonly');
const warnonly = document.getElementById('warnonly');
const showclosed = document.getElementById('showclosed');

function esc(s){ return (s||'').replace(/[&<>"]/g, c => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function warned(l){ return l.warnings && l.warnings.length; }

function render(){
  const term = q.value.trim().toLowerCase();
  let rows = DATA.listings.filter(l => {
    if (!showclosed.checked && !l.active) return false;
    if (newonly.checked && !l.is_new) return false;
    if (warnonly.checked && !warned(l)) return false;
    if (term){
      const hay = (l.company+' '+l.title+' '+l.location).toLowerCase();
      if (!hay.includes(term)) return false;
    }
    return true;
  });

  // Warning section: flagged roles among the currently visible rows.
  const flagged = rows.filter(warned);
  warnEl.innerHTML = flagged.length ? `<div class="warnbox">
    <h2>⚠ Qualification warnings (${flagged.length}) — may not be exclusive; check the posting</h2>
    ${flagged.map(l => `<div class="wrow">${esc(l.company)} — ${esc(l.title)} · `
      + `<em>${esc(l.warnings.join('; '))}</em> · `
      + `<a href="${esc(l.apply_url)}" target="_blank" rel="noopener">apply</a></div>`).join('')}
  </div>` : '';

  const groups = {};
  for (const l of rows){ (groups[l.company] ||= []).push(l); }
  const names = Object.keys(groups).sort((a,b)=>a.toLowerCase().localeCompare(b.toLowerCase()));
  listEl.innerHTML = names.length ? names.map(name => `
    <div class="company">${esc(name)}</div>
    ${groups[name].map(l => `
      <div class="row ${l.active?'':'inactive'}">
        <div class="title">${esc(l.title)}${l.is_new?'<span class="badge">NEW</span>':''}`
        + `${warned(l)?`<span class="warnchip" title="${esc(l.warnings.join('; '))}">⚠</span>`:''}</div>
        <div class="loc">${esc(l.location||'')}</div>
        <div class="date">${esc(l.posted_date||'')}</div>
        <a class="apply" href="${esc(l.apply_url)}" target="_blank" rel="noopener">Apply →</a>
      </div>`).join('')}
  `).join('') : '<div class="empty">No listings match your filters.</div>';
  statsEl.textContent = `${rows.length} shown · ${DATA.total_active} open · `
    + `${DATA.new_count} new · ${DATA.flagged_count} flagged · updated ${DATA.generated_at}`;
}
[q,newonly,warnonly,showclosed].forEach(el => el.addEventListener('input', render));
footEl.innerHTML = 'Sources: ' + DATA.sources.map(s =>
  `${esc(s.source_name)} (${s.n_seen} seen`
  + (s.error?`, <span class="err">error: ${esc(s.error)}</span>`:'')
  + ')').join(' · ');
render();
</script>
</body>
</html>
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def write(
    out_dir: str | Path,
    active_rows: list[dict],
    all_rows: list[dict],
    new_fingerprints: set[str],
    source_status: list[dict],
    qualifications: dict | None = None,
) -> Path:
    """Write listings.json + index.html. Returns the index.html path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    quals = qualifications or {}

    # The HTML shows active rows by default but keeps closed ones available.
    rows = all_rows
    flagged = 0
    for r in rows:
        r["active"] = bool(r.get("active", 1))
        r["is_new"] = r["fingerprint"] in new_fingerprints
        text = " ".join((r.get("company", ""), r.get("title", ""),
                         r.get("location", ""), r.get("raw_snippet", "")))
        r["warnings"] = scan_qualifications(text, quals)
        if r["active"] and r["warnings"]:
            flagged += 1

    payload = {
        "generated_at": _now(),
        "total_active": len(active_rows),
        "new_count": len(new_fingerprints),
        "flagged_count": flagged,
        "sources": source_status,
        "listings": rows,
    }

    (out_dir / "listings.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    html = _HTML_TEMPLATE.replace(
        "__DATA__", json.dumps(payload, ensure_ascii=False)
    )
    index = out_dir / "index.html"
    index.write_text(html, encoding="utf-8")
    return index
