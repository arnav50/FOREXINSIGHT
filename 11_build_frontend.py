"""Build a self-contained HTML dashboard (forexinsight_dashboard.html).
- Multi-asset: reads scan_results.json (from run_all.py) -> watchlist overview + per-asset tabs.
- Single-asset fallback: reads the loose step1-10 json in the folder.
Data is rendered server-side and baked in, so the file opens by double-click (no server).

Usage:  python 11_build_frontend.py [--open]
"""
import json, sys, html, datetime as dt, webbrowser, os

STEP_JSON = ["step1_context.json", "step2_mtf.json", "step3_indicators.json", "step4_candles.json",
             "step5_structure.json", "step6_zones.json", "step7_smc.json", "step8_vcp.json",
             "step9_gann.json", "step10_plan.json"]
TITLES = ["Asset & Market Context", "Multi-Timeframe Trend", "Indicator Analysis", "Candlestick Patterns",
          "Price Action Structure", "Supply & Demand Zones", "Smart Money Concepts", "VCP + 3rd-Leg Breakout",
          "Gann Theory", "Trade Plan & Synthesis"]

def load(f):
    try:
        with open(f) as fh: return json.load(fh)
    except Exception: return None

def esc(x): return html.escape(str(x))

def kv_table(d, keys):
    rows = []
    for k, label in keys:
        if d and k in d and d[k] not in (None, "", [], {}):
            v = d[k]
            if isinstance(v, (dict, list)): v = json.dumps(v, default=str)
            rows.append(f"<tr><td class='k'>{esc(label)}</td><td class='v'>{esc(v)}</td></tr>")
    return f"<table class='kv'>{''.join(rows)}</table>" if rows else ""

def rows_table(lst, cols, limit=12):
    if not lst: return ""
    head = "".join(f"<th>{esc(l)}</th>" for _, l in cols)
    body = []
    for r in lst[:limit]:
        tds = []
        for k, _ in cols:
            v = r.get(k, "")
            if isinstance(v, bool): v = "✔" if v else "—"
            if isinstance(v, (dict, list)): v = json.dumps(v, default=str)
            tds.append(f"<td>{esc(v)}</td>")
        body.append(f"<tr>{''.join(tds)}</tr>")
    extra = f"<div class='more'>+{len(lst)-limit} more…</div>" if len(lst) > limit else ""
    return f"<table class='rows'><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>{extra}"

def badge(ok):
    if ok is True:  return "<span class='badge ok'>CLEARED</span>"
    if ok is False: return "<span class='badge no'>BLOCKED</span>"
    return "<span class='badge na'>—</span>"

# ---------- per-step body renderers ------------------------------------------
def render_step(num, d):
    if d is None: return "<p class='muted'>not run</p>"
    if num == 1:
        sess = (d.get("session") or {}).get("label", "?"); cal = d.get("calendar_48h")
        caln = (len(cal) if isinstance(cal, list) else "n/a"); reg = (d.get("regime") or {}).get("regime", "?")
        r = d.get("resolved") or {}
        out = (f"<table class='kv'><tr><td class='k'>Asset class</td><td class='v'>{esc(r.get('cls'))} — {esc(r.get('pretty'))}</td></tr>"
               f"<tr><td class='k'>Session</td><td class='v'>{esc(sess)}</td></tr>"
               f"<tr><td class='k'>High-impact news 48h</td><td class='v'>{esc(caln)}</td></tr>"
               f"<tr><td class='k'>Regime</td><td class='v'>{esc(reg)}</td></tr></table>")
        out += rows_table(d.get("correlation"), [("ticker","Asset"),("expected","Exp"),("corr30d","30d r"),("verdict","Verdict")])
        return out
    if num == 2:
        t = d.get("tally", {})
        out = f"<p class='lead'>Bull <b>{t.get('bullish')}</b> · Bear <b>{t.get('bearish')}</b> · Side <b>{t.get('sideways')}</b> → <b>{esc(t.get('direction'))}</b></p>"
        return out + rows_table(d.get("timeframes"), [("tf","TF"),("trend","Trend"),("key_level","Key level")])
    if num == 3:
        out = f"<p class='lead'>Aligned <b class='g'>{d.get('aligned')}</b> · Against <b class='r'>{d.get('against')}</b> · Neutral {d.get('neutral')}</p>"
        return out + rows_table(d.get("indicators"), [("name","Indicator"),("reading","Reading"),("aligned","Align")], limit=15)
    if num == 4:
        at = d.get("aligned_triggers_at_structure") or []; cw = d.get("counter_bias_warnings") or []
        out = f"<p class='lead'>{len(at)} aligned trigger(s) · {len(cw)} counter warning(s)</p>"
        return out + rows_table(at, [("tf","TF"),("pattern","Pattern"),("price","Price"),("level","Level"),("volume","Vol")])
    if num == 5:
        st = d.get("structures", {})
        out = "<table class='rows'><thead><tr><th>TF</th><th>Trend</th><th>Last break</th></tr></thead><tbody>"
        for tf, s in st.items():
            b = s.get("last_break", {})
            out += f"<tr><td>{esc(tf)}</td><td>{esc(s.get('trend'))}</td><td>{esc(b.get('type'))} {esc(b.get('dir') or '')} {esc(b.get('status') or '')}</td></tr>"
        out += "</tbody></table>"
        return out + rows_table(d.get("patterns"), [("tf","TF"),("name","Pattern"),("dir","Dir"),("status","Status"),("vol","Vol")])
    if num == 6:
        out = f"<p class='lead'>Price {esc(d.get('price'))} · {len(d.get('approaching_triggers') or [])} fresh ≥4 zone(s) approaching</p>"
        return out + rows_table(d.get("zones"), [("tf","TF"),("kind","Type"),("low","Low"),("high","High"),("state","State"),("score","Sc"),("approaching_now","Now")])
    if num == 7:
        out = f"<p class='lead'>AMD: {esc(d.get('amd_phase'))}</p>"
        out += kv_table(d.get("entry_model", {}), [("1_htf_liquidity_target","HTF target"),("2_ltf_manipulation_sweep","Sweep"),("3_choch_on_entry_tf","CHOCH"),("4_fresh_OB_in_play","Fresh OB"),("premium_discount_favourable","P/D ok")])
        return out + rows_table(d.get("order_blocks"), [("tf","TF"),("dir","Dir"),("low","Low"),("high","High"),("state","State"),("near_price","Play")])
    if num == 8:
        pt = d.get("prior_trend", {})
        out = f"<p class='lead'>Prior trend {esc(pt.get('move_pct'))}% · {d.get('n_contractions')} contractions · pivot {esc(d.get('pivot'))}</p>"
        out += kv_table(d.get("breakout", {}), [("beyond_pivot","Beyond pivot"),("exceeds_leg1","Exceeds L1"),("volume_expansion","Vol exp"),("confirmed","Confirmed")])
        out += f"<p>3rd leg: <b>{'yes' if d.get('is_third_leg') else 'no'}</b> · extended {'yes' if d.get('extended') else 'no'}</p>"
        return out + rows_table(d.get("contractions"), [("hi","High"),("lo","Low"),("depth_pct","Depth%")])
    if num == 9:
        out = kv_table(d, [("price_vs_1x1_from_low","vs 1×1 (low)"),("price_vs_1x1_from_high","vs 1×1 (high)"),("nearest_sq9","Nearest Sq9"),("seasonal","Seasonal")])
        na = d.get("nearest_angle", {})
        out += f"<p>Nearest angle <b>{esc(na.get('name'))} @ {esc(na.get('value'))}</b> (on: {'yes' if na.get('on_angle') else 'no'}) · Sq9 on: {'yes' if d.get('on_sq9') else 'no'}</p>"
        ac = d.get("time_cycles_active") or []
        out += ("<div class='sub'>Active cycles</div>" + rows_table(ac, [("period","Days"),("from","From"),("turn_date","Turn")])) if ac else "<p class='muted'>no active cycle</p>"
        return out
    if num == 10:
        out = f"<p class='lead'>Confluence <b class='{'g' if (d.get('score') or 0)>=7 else 'r'}'>{d.get('score')}/10</b> (need {d.get('threshold')})</p>"
        out += rows_table(d.get("confluence_table"), [("item","Confirmation"),("scored","✓")], limit=10)
        tgt = d.get("targets") or []
        plan = [("Direction", d.get("direction")), ("Entry", d.get("entry")), ("Stop", f"{d.get('stop')} ({d.get('stop_reason')})")]
        for i, t in enumerate(tgt, 1): plan.append((f"T{i}", f"{t.get('price')} (1:{t.get('rr')})"))
        sz = d.get("position_sizing", {})
        plan.append(("Size", f"{sz.get('lots_standard')} lots" if sz.get("type") == "FX" else f"{sz.get('qty')} units · {sz.get('pct_of_account')}%"))
        out += "<div class='sub'>Trade plan</div><table class='kv'>" + "".join(f"<tr><td class='k'>{esc(a)}</td><td class='v'>{esc(b)}</td></tr>" for a, b in plan if b is not None) + "</table>"
        out += "<div class='sub'>Pre-order checks</div>" + kv_table(d.get("pre_order_checks", {}), [(k, k.replace('_',' ')) for k in (d.get("pre_order_checks") or {})])
        return out
    return ""

def asset_meta(bundle):
    s1, s3, s6, s10 = bundle.get("step1_context.json") or {}, bundle.get("step3_indicators.json") or {}, bundle.get("step6_zones.json") or {}, bundle.get("step10_plan.json") or {}
    cls = (s1.get("resolved") or {}).get("cls") or s10.get("asset_class") or "—"
    pretty = (s1.get("resolved") or {}).get("pretty") or s3.get("pretty") or "—"
    bias = s3.get("bias") or s10.get("bias") or "—"
    price = s10.get("entry") or s6.get("price") or "—"
    score = s10.get("score"); qual = bool(s10.get("qualifies"))
    gates = sum(1 for f in STEP_JSON if (bundle.get(f) or {}).get("gate_cleared"))
    return dict(cls=cls, pretty=pretty, bias=bias, price=price, score=score, qual=qual, gates=gates)

def cards_for(bundle):
    out = []
    for i, f in enumerate(STEP_JSON, 1):
        d = bundle.get(f); gate = (d or {}).get("gate_cleared")
        full = " full" if i in (1, 10) else ""
        out.append(f"<section class='card{full}'><header><span class='num'>{i}</span><h2>{esc(TITLES[i-1])}</h2>{badge(gate)}</header><div class='body'>{render_step(i, d)}</div></section>")
    return "".join(out)

CSS = """
:root{--bg:#0d1117;--card:#161b22;--bd:#30363d;--tx:#e6edf3;--mut:#8b949e;--ok:#2ea043;--no:#da3633;--ac:#58a6ff}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif;background:var(--bg);color:var(--tx)}
.top{position:sticky;top:0;z-index:5;background:linear-gradient(180deg,#161b22,#0d1117);border-bottom:1px solid var(--bd);padding:14px 24px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.top h1{font-size:20px;margin:0;letter-spacing:.5px}.tk{color:var(--ac);font-weight:600}
.pill{padding:3px 10px;border-radius:20px;border:1px solid var(--bd);font-size:12px;color:var(--mut)}.pill b{color:var(--tx)}
.wrap{max-width:1180px;margin:20px auto;padding:0 20px}
h3.sec{font-size:13px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);margin:18px 4px 8px}
table.overview{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--bd);border-radius:12px;overflow:hidden}
.overview th{text-align:left;font-size:11px;text-transform:uppercase;color:var(--mut);padding:10px 12px;border-bottom:1px solid var(--bd);background:#1b2230}
.overview td{padding:10px 12px;border-bottom:1px solid #21262d}
.overview tr:last-child td{border-bottom:none}.overview tr.clickable{cursor:pointer}.overview tr.clickable:hover{background:#1b2230}
.scorecell{font-weight:800}.g{color:#3fb950}.r{color:#f85149}
.v-ok{color:#3fb950;font-weight:700}.v-no{color:#8b949e}
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:18px 0 10px}
.tab{padding:7px 12px;border:1px solid var(--bd);border-radius:8px;background:var(--card);color:var(--tx);cursor:pointer;font-size:13px}
.tab.active{border-color:var(--ac);color:var(--ac);background:#11203a}
.tab .b{font-weight:800;margin-left:6px}
.asset{display:none}.asset.active{display:block}
.assethdr{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:6px 0 12px}
.verdict{font-weight:700;padding:6px 14px;border-radius:8px;font-size:14px}
.verdict.ok{background:rgba(46,160,67,.15);color:#3fb950;border:1px solid var(--ok)}
.verdict.no{background:rgba(218,54,51,.12);color:#f85149;border:1px solid var(--no)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;overflow:hidden}.card.full{grid-column:1/-1}
.card header{display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid var(--bd);background:#1b2230}
.card .num{width:24px;height:24px;border-radius:50%;background:var(--ac);color:#04111f;display:grid;place-items:center;font-weight:800;font-size:12px}
.card h2{font-size:14px;margin:0;flex:1}
.badge{font-size:10px;font-weight:700;padding:3px 8px;border-radius:6px}
.badge.ok{background:rgba(46,160,67,.15);color:#3fb950}.badge.no{background:rgba(218,54,51,.12);color:#f85149}.badge.na{background:#21262d;color:var(--mut)}
.body{padding:12px 14px}.lead{margin:0 0 8px}.lead b{color:#fff}
.sub{margin:10px 0 5px;font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut)}
table.kv,table.rows{width:100%;border-collapse:collapse;font-size:12.5px}
.kv td{padding:4px 8px;border-bottom:1px solid #21262d;vertical-align:top}.kv .k{color:var(--mut);width:44%}
.rows th{text-align:left;color:var(--mut);font-weight:600;padding:5px 8px;border-bottom:1px solid var(--bd);font-size:11px;text-transform:uppercase}
.rows td{padding:5px 8px;border-bottom:1px solid #21262d}.rows tbody tr:hover{background:#1b2230}
.muted{color:var(--mut);font-style:italic}.more{color:var(--mut);font-size:11px;padding:4px 8px}
footer{text-align:center;color:var(--mut);font-size:12px;padding:24px}
"""

def main():
    scan = load("scan_results.json")
    if scan and scan.get("assets"):
        assets = scan["assets"]; generated = scan.get("generated", "")
    else:  # single-asset fallback
        bundle = {f: load(f) for f in STEP_JSON}
        m = asset_meta(bundle)
        assets = [{"symbol": m["pretty"], "steps": bundle, "score": m["score"], "qualifies": m["qual"], "gates": m["gates"]}]
        generated = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    # overview rows
    ov = []
    for idx, a in enumerate(assets):
        m = asset_meta(a["steps"]); a["_m"] = m
        vclass = "v-ok" if m["qual"] else "v-no"; verdict = "TRADE" if m["qual"] else "no-trade"
        sc = m["score"] if m["score"] is not None else "—"
        ov.append(f"<tr class='clickable' onclick=\"showAsset({idx})\">"
                  f"<td><b>{esc(a['symbol'])}</b> <span class='tk'>{esc(m['pretty'])}</span></td><td>{esc(m['cls'])}</td>"
                  f"<td>{esc(m['bias'])}</td><td>{esc(m['price'])}</td>"
                  f"<td class='scorecell {'g' if (m['score'] or 0)>=7 else 'r'}'>{sc}/10</td>"
                  f"<td>{m['gates']}/10</td><td class='{vclass}'>{verdict}</td></tr>")
    overview = ("<table class='overview'><thead><tr><th>Pair</th><th>Class</th><th>Bias</th><th>Price</th>"
                "<th>Score</th><th>Gates</th><th>Verdict</th></tr></thead><tbody>" + "".join(ov) + "</tbody></table>")

    # tabs + per-asset sections
    tabs = []; sections = []
    for idx, a in enumerate(assets):
        m = a["_m"]; act = " active" if idx == 0 else ""
        tabs.append(f"<button class='tab{act}' id='tab{idx}' onclick='showAsset({idx})'>{esc(a['symbol'])}"
                    f"<span class='b {'g' if (m['score'] or 0)>=7 else 'r'}'>{m['score'] if m['score'] is not None else '—'}</span></button>")
        vclass = "ok" if m["qual"] else "no"; verdict = "TRADE QUALIFIES" if m["qual"] else "NO TRADE"
        hdr = (f"<div class='assethdr'><span class='pill'>Class <b>{esc(m['cls'])}</b></span>"
               f"<span class='pill'>Bias <b>{esc(m['bias'])}</b></span>"
               f"<span class='pill'>Price <b>{esc(m['price'])}</b></span>"
               f"<span class='pill'>Gates <b>{m['gates']}/10</b></span>"
               f"<span class='pill'>Score <b>{m['score'] if m['score'] is not None else '—'}/10</b></span>"
               f"<span class='verdict {vclass}'>{verdict}</span></div>")
        sections.append(f"<div class='asset{act}' id='asset{idx}'>{hdr}<div class='grid'>{cards_for(a['steps'])}</div></div>")

    nqual = sum(1 for a in assets if a.get("qualifies"))
    page = f"""<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>ForexInsight — Watchlist</title>
<style>{CSS}</style></head><body>
<div class='top'><h1>Forex<span class='tk'>Insight</span></h1>
<span class='pill'>Watchlist <b>{len(assets)}</b></span>
<span class='pill'>Qualifying <b class='{'g' if nqual else ''}'>{nqual}</b></span>
<span class='pill'>Scanned <b>{esc(generated)}</b></span></div>
<div class='wrap'>
<h3 class='sec'>Watchlist Overview (click a row / tab for detail)</h3>
{overview}
<div class='tabs'>{''.join(tabs)}</div>
{''.join(sections)}
</div>
<footer>Generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} · real market data · 10-step institutional pipeline · gates enforced at synthesis</footer>
<script>
function showAsset(i){{
  document.querySelectorAll('.asset').forEach((e,j)=>e.classList.toggle('active',j===i));
  document.querySelectorAll('.tab').forEach((e,j)=>e.classList.toggle('active',j===i));
  window.scrollTo({{top:0,behavior:'smooth'}});
}}
</script></body></html>"""

    with open("forexinsight_dashboard.html", "w", encoding="utf-8") as fh: fh.write(page)
    print(f"[OK] dashboard built: {len(assets)} asset(s), {nqual} qualifying ({len(page)//1024} KB)")
    if "--open" in sys.argv:
        webbrowser.open("file://" + os.path.abspath("forexinsight_dashboard.html")); print("[OK] opened browser")

if __name__ == "__main__":
    main()
