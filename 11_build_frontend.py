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

def fmt(x): return esc(x) if x is not None else "—"

def _pip_size(tkr):
    """Pip size for live proximity/alerts. FX only; metals/indices show raw price."""
    if not tkr: return None
    if tkr.endswith("JPY=X"): return 0.01
    if tkr.endswith("=X"):    return 0.0001
    return None

# ---------- trade cards -------------------------------------------------------
def _size_line(d):
    sz = d.get("position_sizing", {}); risk_amt = d.get("risk_amount")
    if sz.get("type") == "FX":
        warn = ("<br><span class='warn'>⚠ Below typical broker minimum (0.01 lot / 1,000 units) — "
                "not tradeable at most brokers at this account/risk.</span>") if sz.get("below_broker_min") else ""
        return (f"Trade <b>{fmt(sz.get('lots_standard'))}</b> standard lots &middot; "
                f"stop = <b>{fmt(sz.get('stop_pips'))}</b> pips &middot; "
                f"risking <b>${fmt(risk_amt)}</b> ({fmt(d.get('risk_pct'))}% of account){warn}")
    return (f"Trade <b>{fmt(sz.get('qty'))}</b> units &middot; "
            f"notional <b>${fmt(sz.get('notional'))}</b> ({fmt(sz.get('pct_of_account'))}% of account) &middot; "
            f"risking <b>${fmt(risk_amt)}</b>")

def _trade_card(a, idx, vkey, *, best=False):
    """Render one big entry/stop/target card. `best` = a non-qualifying top pick."""
    d = a["steps"].get("step10_plan.json") or {}; m = a["_m"]
    direction = d.get("direction", "—"); dl = "long" if direction == "LONG" else "short"
    arrow = "▲" if dl == "long" else "▼"
    tgts = "".join(
        f"<div class='tgt'><span class='lbl'>Target {j} &middot; 1:{fmt(t.get('rr'))}</span>"
        f"<span class='val'>{fmt(t.get('price'))}</span></div>"
        for j, t in enumerate(d.get("targets") or [], 1)) or "<div class='muted'>no targets computed</div>"
    if best:
        pill = f"<span class='scorepill warnpill'>BEST PICK {fmt(d.get('score'))}/10 &middot; below gate</span>"
    else:
        pill = f"<span class='scorepill'>QUALIFIES {fmt(d.get('score'))}/10</span>"
    tkr = d.get("ticker") or ""
    pip = _pip_size(tkr)
    tgt_prices = ",".join(str(t.get("price")) for t in (d.get("targets") or []) if t.get("price") is not None)
    live_row = (
        f"<div class='tliverow' data-tkr='{esc(tkr)}' data-entry='{fmt(d.get('entry'))}' "
        f"data-stop='{fmt(d.get('stop'))}' data-dir='{esc(direction)}' data-tgts='{esc(tgt_prices)}' "
        f"data-pip='{pip if pip else ''}'>"
        f"<span class='tlivetag'>● LIVE</span><span class='tlivepx'>—</span>"
        f"<span class='tliveprox muted'></span>"
        f"<span class='tlivealert al-wait'>waiting for feed…</span></div>")
    return (
        f"<div class='tcard {dl}{' bestcard' if best else ''}'>"
        f"<div class='tcard-h'><span class='sym'>{esc(a['symbol'])}</span>"
        f"<span class='pretty'>{esc(m['pretty'])}</span>"
        f"<span class='dirbadge {dl}'>{esc(direction)} {arrow}</span>{pill}</div>"
        f"<div class='tnums'>"
        f"<div class='tnum'><span class='lbl'>Entry</span><span class='val'>{fmt(d.get('entry'))}</span></div>"
        f"<div class='tnum stopn'><span class='lbl'>Stop loss</span><span class='val'>{fmt(d.get('stop'))}</span>"
        f"<span class='sub2'>{esc(d.get('stop_reason') or '')}</span></div></div>"
        f"{live_row}"
        f"<div class='tgts'>{tgts}</div>"
        f"<div class='tsize'>{_size_line(d)}</div>"
        f"<button class='tbtn' onclick=\"showAsset('{vkey}',{idx})\">See the full 10-step analysis →</button>"
        f"</div>")

def trade_panel(assets, mode, vkey):
    """Big, plain-language card(s) for the qualifying trade(s) at the very top.
    If nothing qualifies, still surface the single best-scoring pair with its
    entry/stop/targets so the user always sees the best available setup."""
    head = f"<h3 class='sec'>★ Actionable Trade Plan{f' &middot; {esc(mode)} mode' if mode else ''}</h3>"
    quals = [(i, a) for i, a in enumerate(assets) if a.get("qualifies")]
    if quals:
        cards = "".join(_trade_card(a, idx, vkey) for idx, a in quals)
        return head + "<div class='tgrid'>" + cards + "</div>"
    if not assets:
        return head + "<div class='noqual'><div class='nq-x'>⊘</div><div><b>No data.</b></div></div>"
    # nothing qualifies → assets are pre-sorted by score desc, so [0] is the best available
    best_idx, best_a = max(enumerate(assets), key=lambda t: (t[1].get("_m", {}).get("score") or 0))
    note = (f"<div class='noqual'><div class='nq-x'>⊘</div><div>"
            f"<b>No setup clears the gate right now</b> (needs 7/10 confluence <b>and</b> ≥1:2 R:R). "
            f"Below is the <b>best available {esc(mode or '')} pair</b> — treat as watch-list, not a green light.</div></div>")
    return head + note + "<div class='tgrid'>" + _trade_card(best_a, best_idx, vkey, best=True) + "</div>"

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
/* ---- top actionable trade-plan panel ---- */
.tgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:14px;margin-bottom:8px}
.tcard{background:var(--card);border:1px solid var(--bd);border-left:5px solid var(--mut);border-radius:12px;padding:16px 18px}
.tcard.long{border-left-color:var(--ok)}.tcard.short{border-left-color:var(--no)}
.tcard-h{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.tcard-h .sym{font-size:22px;font-weight:800}.tcard-h .pretty{color:var(--mut);font-size:13px}
.dirbadge{margin-left:auto;font-weight:800;font-size:13px;padding:4px 12px;border-radius:8px}
.dirbadge.long{background:rgba(46,160,67,.18);color:#3fb950}.dirbadge.short{background:rgba(218,54,51,.16);color:#f85149}
.scorepill{font-weight:700;font-size:11px;color:#3fb950;border:1px solid var(--ok);padding:4px 9px;border-radius:6px}
.tnums{display:flex;gap:12px;margin-bottom:12px}
.tnum{flex:1;background:#0d1117;border:1px solid var(--bd);border-radius:8px;padding:10px 12px}
.tnum .lbl{display:block;font-size:11px;text-transform:uppercase;color:var(--mut);letter-spacing:.5px}
.tnum .val{font-size:21px;font-weight:800}.tnum.stopn .val{color:#f85149}
.tnum .sub2{display:block;font-size:11px;color:var(--mut);margin-top:2px}
.tgts{display:flex;gap:10px;margin-bottom:12px;flex-wrap:wrap}
.tgt{flex:1;min-width:92px;background:rgba(46,160,67,.07);border:1px solid #21372a;border-radius:8px;padding:8px 10px;text-align:center}
.tgt .lbl{display:block;font-size:11px;color:var(--mut)}.tgt .val{font-size:16px;font-weight:700;color:#3fb950}
.tsize{font-size:12.5px;background:#0d1117;border:1px solid var(--bd);border-radius:8px;padding:9px 12px;margin-bottom:12px}.tsize b{color:#fff}
.tbtn{width:100%;padding:9px;border:1px solid var(--ac);background:#11203a;color:var(--ac);border-radius:8px;cursor:pointer;font-size:13px;font-weight:600}
.tbtn:hover{background:#16294a}
.noqual{display:flex;gap:14px;align-items:center;background:var(--card);border:1px solid var(--bd);border-left:5px solid var(--mut);border-radius:12px;padding:16px 18px;margin-bottom:8px}
.noqual .nq-x{font-size:32px;color:var(--mut)}.noqual b{color:var(--tx)}
/* ---- top-level Swing / Intraday view switcher ---- */
.viewtabs{display:flex;gap:8px;margin:16px 0 4px}
.viewtab{padding:10px 18px;border:1px solid var(--bd);border-radius:10px;background:var(--card);color:var(--mut);cursor:pointer;font-size:15px;font-weight:700}
.viewtab.active{border-color:var(--ac);color:var(--tx);background:#11203a}
.viewtab .vb{margin-left:8px;font-size:11px;font-weight:700;color:var(--mut);background:#0d1117;border:1px solid var(--bd);border-radius:6px;padding:2px 7px}
.viewtab.active .vb{color:#3fb950}
.view{display:none}.view.active{display:block}
.viewmeta{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 2px}
.bestcard{border-style:dashed}
.warnpill{color:#d29922;border-color:#9e6a03}
.tsize .warn{color:#d29922}
/* ---- live WebSocket bridge UI ---- */
.livebar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:8px 24px;font-size:12.5px;
  border-bottom:1px solid var(--bd);background:#10151d}
.livebar .dot{font-size:11px}
.livebar.off{color:var(--mut)}.livebar.off .dot{color:#8b949e}
.livebar.on{color:var(--tx)}.livebar.on .dot{color:#3fb950;animation:pulse 1.6s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
#livetick{color:var(--mut)}#liveana{margin-left:auto;color:#d29922}
.pxlive{transition:background .3s}
.pxlive.tickup{background:rgba(46,160,67,.18)}.pxlive.tickdn{background:rgba(218,54,51,.16)}
.pxlive .pxval{font-variant-numeric:tabular-nums}
.pxchg{margin-left:6px;font-size:11px}.pxchg.up{color:#3fb950}.pxchg.down{color:#f85149}
.tliverow{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:#0d1117;border:1px solid var(--bd);
  border-radius:8px;padding:8px 12px;margin-bottom:12px;font-size:12.5px}
.tlivetag{font-size:10px;font-weight:800;color:#3fb950;letter-spacing:.5px}
.tlivepx{font-size:17px;font-weight:800;font-variant-numeric:tabular-nums}
.tliveprox{color:var(--mut)}
.tlivealert{margin-left:auto;font-weight:700;padding:3px 9px;border-radius:6px;font-size:11px}
.al-wait{color:var(--mut);background:#161b22}
.al-entry{color:#58a6ff;background:rgba(88,166,255,.14)}
.al-tgt{color:#3fb950;background:rgba(46,160,67,.16)}
.al-stop{color:#f85149;background:rgba(218,54,51,.16)}
"""

def build_view(assets, mode, generated, vkey, active):
    """Render one complete view (trade panel + overview + per-asset tabs/sections).
    All ids/handlers are namespaced by vkey so multiple views coexist on one page."""
    for a in assets: a["_m"] = asset_meta(a["steps"])
    # overview rows
    ov = []
    for idx, a in enumerate(assets):
        m = a["_m"]
        vclass = "v-ok" if m["qual"] else "v-no"; verdict = "TRADE" if m["qual"] else "no-trade"
        sc = m["score"] if m["score"] is not None else "—"
        tkr = (a["steps"].get("step10_plan.json") or {}).get("ticker") or ""
        ov.append(f"<tr class='clickable' onclick=\"showAsset('{vkey}',{idx})\">"
                  f"<td><b>{esc(a['symbol'])}</b> <span class='tk'>{esc(m['pretty'])}</span></td><td>{esc(m['cls'])}</td>"
                  f"<td>{esc(m['bias'])}</td>"
                  f"<td class='pxlive' data-tkr='{esc(tkr)}'><span class='pxval'>{esc(m['price'])}</span>"
                  f"<span class='pxchg'></span></td>"
                  f"<td class='scorecell {'g' if (m['score'] or 0)>=7 else 'r'}'>{sc}/10</td>"
                  f"<td>{m['gates']}/10</td><td class='{vclass}'>{verdict}</td></tr>")
    overview = ("<table class='overview'><thead><tr><th>Pair</th><th>Class</th><th>Bias</th><th>Price</th>"
                "<th>Score</th><th>Gates</th><th>Verdict</th></tr></thead><tbody>" + "".join(ov) + "</tbody></table>")
    # tabs + per-asset sections
    tabs = []; sections = []
    for idx, a in enumerate(assets):
        m = a["_m"]; act = " active" if idx == 0 else ""
        tabs.append(f"<button class='tab{act}' id='tab-{vkey}-{idx}' onclick=\"showAsset('{vkey}',{idx})\">{esc(a['symbol'])}"
                    f"<span class='b {'g' if (m['score'] or 0)>=7 else 'r'}'>{m['score'] if m['score'] is not None else '—'}</span></button>")
        vclass = "ok" if m["qual"] else "no"; verdict = "TRADE QUALIFIES" if m["qual"] else "NO TRADE"
        hdr = (f"<div class='assethdr'><span class='pill'>Class <b>{esc(m['cls'])}</b></span>"
               f"<span class='pill'>Bias <b>{esc(m['bias'])}</b></span>"
               f"<span class='pill'>Price <b>{esc(m['price'])}</b></span>"
               f"<span class='pill'>Gates <b>{m['gates']}/10</b></span>"
               f"<span class='pill'>Score <b>{m['score'] if m['score'] is not None else '—'}/10</b></span>"
               f"<span class='verdict {vclass}'>{verdict}</span></div>")
        sections.append(f"<div class='asset{act}' id='asset-{vkey}-{idx}'>{hdr}<div class='grid'>{cards_for(a['steps'])}</div></div>")
    panel = trade_panel(assets, mode, vkey)
    nqual = sum(1 for a in assets if a.get("qualifies"))
    meta = (f"<div class='viewmeta'><span class='pill'>Watchlist <b>{len(assets)}</b></span>"
            f"<span class='pill'>Qualifying <b class='{'g' if nqual else ''}'>{nqual}</b></span>"
            f"<span class='pill'>Scanned <b>{esc(generated)}</b></span></div>")
    body = (f"{meta}{panel}"
            f"<h3 class='sec'>Watchlist Overview (click a row / tab for detail)</h3>{overview}"
            f"<div class='tabs'>{''.join(tabs)}</div>{''.join(sections)}")
    return f"<div class='view{' active' if active else ''}' id='view-{vkey}'>{body}</div>", nqual


def load_scan(path):
    scan = load(path)
    if scan and scan.get("assets"):
        return scan["assets"], scan.get("generated", ""), scan.get("mode")
    return None, None, None


def main():
    views = []                                                   # (vkey, label, assets, mode, generated)
    sw_assets, sw_gen, sw_mode = load_scan("scan_results.json")
    if sw_assets is not None:
        views.append(("swing", "📊 Swing", sw_assets, sw_mode or "SWING", sw_gen))
    id_assets, id_gen, id_mode = load_scan("scan_results_intraday.json")
    if id_assets is not None:
        views.append(("intraday", "⚡ Intraday", id_assets, id_mode or "INTRADAY", id_gen))
    if not views:  # single-asset fallback (loose step json)
        bundle = {f: load(f) for f in STEP_JSON}
        m = asset_meta(bundle)
        assets = [{"symbol": m["pretty"], "steps": bundle, "score": m["score"], "qualifies": m["qual"], "gates": m["gates"]}]
        views.append(("swing", "📊 Scan", assets, None, dt.datetime.now().strftime("%Y-%m-%d %H:%M")))

    view_html = []; view_tabs = []; total_qual = 0
    for n, (vkey, label, assets, mode, gen) in enumerate(views):
        html_block, nqual = build_view(assets, mode, gen, vkey, active=(n == 0))
        total_qual += nqual
        view_html.append(html_block)
        view_tabs.append(f"<button class='viewtab{' active' if n==0 else ''}' id='vtab-{vkey}' "
                         f"onclick=\"showView('{vkey}')\">{esc(label)}"
                         f"<span class='vb'>{nqual} qual</span></button>")
    # only show the view switcher when there's more than one view
    switcher = f"<div class='viewtabs'>{''.join(view_tabs)}</div>" if len(views) > 1 else ""
    modes = " + ".join(esc(v[3]) for v in views if v[3])

    page = f"""<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'><title>ForexInsight — Watchlist</title>
<style>{CSS}</style></head><body>
<div class='top'><h1>Forex<span class='tk'>Insight</span></h1>
{f"<span class='pill'>Mode <b>{modes}</b></span>" if modes else ""}
<span class='pill'>Views <b>{len(views)}</b></span>
<span class='pill'>Qualifying <b class='{'g' if total_qual else ''}'>{total_qual}</b></span></div>
<div id='livebar' class='livebar off'><span class='dot'>●</span>
<span id='livestate'>live feed offline — run <b>py -3.10 live_server.py</b> for real-time updates</span>
<span id='livetick'></span><span id='liveana'></span></div>
<div class='wrap'>
{switcher}
{''.join(view_html)}
</div>
<footer>Generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} · real market data · 10-step institutional pipeline · gates enforced at synthesis</footer>
<script>
function showView(v){{
  document.querySelectorAll('.view').forEach(e=>e.classList.toggle('active',e.id==='view-'+v));
  document.querySelectorAll('.viewtab').forEach(e=>e.classList.toggle('active',e.id==='vtab-'+v));
  window.scrollTo({{top:0,behavior:'smooth'}}); saveState();
}}
function showAsset(v,i){{
  const root=document.getElementById('view-'+v);
  root.querySelectorAll('.asset').forEach((e,j)=>e.classList.toggle('active',j===i));
  root.querySelectorAll('.tab').forEach((e,j)=>e.classList.toggle('active',j===i));
  window.scrollTo({{top:0,behavior:'smooth'}}); saveState();
}}
/* ---------- live WebSocket client (connects to local bridge) ---------- */
const WS_URL=(new URLSearchParams(location.search).get('ws'))||localStorage.getItem('fi_ws')||((location.protocol==='file:'||location.hostname==='localhost'||location.hostname==='127.0.0.1')?'ws://localhost:8765':'wss://forexinsight.onrender.com');
let ws=null, lastPx={{}};
function fmtNum(x){{ if(x==null||isNaN(x)) return '—';
  return x>=1000? x.toFixed(2) : x>=100? x.toFixed(3) : x.toFixed(5); }}
function setBar(txt,cls){{ const b=document.getElementById('livebar'); if(!b) return;
  b.className='livebar '+cls; document.getElementById('livestate').innerHTML=txt; }}
function connect(){{
  try{{ ws=new WebSocket(WS_URL); }}catch(e){{ return; }}
  ws.onopen=()=>setBar('LIVE — streaming from Yahoo via local bridge','on');
  ws.onclose=()=>{{ setBar('reconnecting to live bridge…','off'); setTimeout(connect,2500); }};
  ws.onerror=()=>{{ try{{ws.close();}}catch(e){{}} }};
  ws.onmessage=(ev)=>{{ let m; try{{m=JSON.parse(ev.data);}}catch(e){{return;}} handle(m); }};
}}
function handle(m){{
  if(m.type==='tick') onTick(m);
  else if(m.type==='rebuilt') onRebuilt(m);
  else if(m.type==='status') document.getElementById('liveana').textContent=m.text||'';
}}
function onTick(m){{
  const id=m.id, px=m.price; if(px==null) return;
  const prev=lastPx[id]; lastPx[id]=px;
  const dir= prev==null?0:(px>prev?1:(px<prev?-1:0));
  document.querySelectorAll('.pxlive').forEach(td=>{{
    if(td.getAttribute('data-tkr')!==id) return;
    const v=td.querySelector('.pxval'); if(v) v.textContent=fmtNum(px);
    const c=td.querySelector('.pxchg');
    if(c && m.changePct!=null){{ c.textContent=(m.changePct>=0?'+':'')+m.changePct.toFixed(2)+'%';
      c.className='pxchg '+(m.changePct>=0?'up':'down'); }}
    td.classList.remove('tickup','tickdn'); if(dir>0) td.classList.add('tickup'); else if(dir<0) td.classList.add('tickdn');
  }});
  document.querySelectorAll('.tliverow').forEach(row=>{{ if(row.getAttribute('data-tkr')===id) updateProx(row,px); }});
  const t=m.time?new Date(m.time):new Date();
  document.getElementById('livetick').textContent='· last: '+id+' '+fmtNum(px)+' @ '+t.toLocaleTimeString();
}}
function updateProx(row,px){{
  const entry=parseFloat(row.dataset.entry), stop=parseFloat(row.dataset.stop), dir=row.dataset.dir;
  const pip=row.dataset.pip? parseFloat(row.dataset.pip):null;
  const tgts=(row.dataset.tgts||'').split(',').filter(x=>x).map(Number);
  const pxEl=row.querySelector('.tlivepx'); if(pxEl) pxEl.textContent=fmtNum(px);
  const d=(a,b)=> pip? (Math.abs(a-b)/pip).toFixed(1)+' pips' : Math.abs(a-b).toPrecision(4);
  const prox=row.querySelector('.tliveprox');
  if(prox && !isNaN(entry) && !isNaN(stop)) prox.textContent='Δ entry '+d(px,entry)+'  ·  Δ stop '+d(px,stop);
  const al=row.querySelector('.tlivealert'); if(!al) return;
  const long=dir==='LONG';
  let txt='… waiting for entry', cls='al-wait';
  if(!isNaN(stop) && ((long&&px<=stop)||(!long&&px>=stop))){{ txt='⛔ STOP HIT'; cls='al-stop'; }}
  else{{ let hit=-1; tgts.forEach((tp,i)=>{{ if((long&&px>=tp)||(!long&&px<=tp)) hit=i; }});
    if(hit>=0){{ txt='🎯 TARGET '+(hit+1)+' HIT'; cls='al-tgt'; }}
    else if(!isNaN(entry) && ((long&&px>=entry)||(!long&&px<=entry))){{ txt='▶ ENTRY TRIGGERED'; cls='al-entry'; }}
  }}
  al.textContent=txt; al.className='tlivealert '+cls;
}}
function onRebuilt(m){{
  document.getElementById('liveana').textContent='🔄 re-analysis complete '+(m.generated||'')+' — reloading…';
  saveState(); setTimeout(()=>location.reload(),900);
}}
function saveState(){{ try{{
  const av=[...document.querySelectorAll('.view')].find(v=>v.classList.contains('active'));
  const st={{view:av?av.id.replace('view-',''):null, tabs:{{}}}};
  document.querySelectorAll('.view').forEach(v=>{{ const vk=v.id.replace('view-','');
    st.tabs[vk]=[...v.querySelectorAll('.asset')].findIndex(x=>x.classList.contains('active')); }});
  localStorage.setItem('fi_live_state',JSON.stringify(st));
}}catch(e){{}} }}
function restoreState(){{ try{{
  const st=JSON.parse(localStorage.getItem('fi_live_state')||'{{}}');
  if(st.view && document.getElementById('view-'+st.view)) showView(st.view);
  if(st.tabs) Object.entries(st.tabs).forEach(([vk,i])=>{{ if(i>=0 && document.getElementById('view-'+vk)) showAsset(vk,i); }});
}}catch(e){{}} }}
restoreState(); connect();
</script></body></html>"""

    with open("forexinsight_dashboard.html", "w", encoding="utf-8") as fh: fh.write(page)
    print(f"[OK] dashboard built: {len(views)} view(s), {total_qual} qualifying ({len(page)//1024} KB)")
    if "--open" in sys.argv:
        webbrowser.open("file://" + os.path.abspath("forexinsight_dashboard.html")); print("[OK] opened browser")

if __name__ == "__main__":
    main()
