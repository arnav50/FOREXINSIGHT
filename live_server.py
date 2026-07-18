"""Live WebSocket bridge for ForexInsight — real-time price streaming + continuous re-analysis.

WHY this exists: the rest of the pipeline is request/response (Yahoo REST, run once,
bake a static dashboard). This adds a true WebSocket path so the dashboard updates live:

  Yahoo streamer  --(wss)-->  live_server.py  --(ws://localhost)-->  dashboard (browser)

It does two things at once:
  1. Streams live prices from Yahoo's WebSocket (wss://streamer.finance.yahoo.com),
     decodes the protobuf ticks, and re-broadcasts them to every open dashboard.
  2. Re-runs the FULL 10-step analysis in a continuous loop (run_all swing + intraday
     -> rebuild dashboard) and tells the browser to reload when a fresh scan lands.

Usage:
  py -3.10 live_server.py                    # build+open dashboard, stream prices, re-analyze in a loop
  py -3.10 live_server.py --no-open          # don't launch a browser
  py -3.10 live_server.py --no-reanalyze     # prices only (no background re-scan)
  py -3.10 live_server.py --port 8765 --min-interval 30 --account 100 --risk 1
  py -3.10 live_server.py EURUSD=X XAUUSD ...  # override the subscription list

Notes:
- "Full re-analysis per tick" isn't physically possible (ticks arrive many times/second;
  a 9-pair scan takes ~a minute of REST calls). So prices stream continuously on every
  tick, and the full re-analysis runs back-to-back in a loop with a --min-interval floor
  so Yahoo doesn't rate-limit us. That is the faithful "always re-analyzing from live data".
- The dashboard connects to ws://localhost:PORT on its own. If this server isn't running,
  the dashboard still opens as a normal static file (it just shows the last baked scan).
"""
import asyncio, base64, http, json, logging, os, struct, sys, webbrowser, datetime as dt
import websockets
from websockets.datastructures import Headers
from websockets.http11 import Response

# Render (and its port scanner / health checks) fire plain HTTP + bare TCP probes at
# this port. A WebSocket-only server rejects each one from deep inside the handshake and
# dumps a full traceback. We answer HTTP probes ourselves (see process_request) and quiet
# the residual handshake noise (empty TCP connects, HEAD probes that error before we see them).
logging.getLogger("websockets.server").setLevel(logging.CRITICAL)

YF_WS   = "wss://streamer.finance.yahoo.com/?version=2"
DEFAULT = ["EURUSD", "GBPJPY", "XAUUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"]
DASHBOARD_FILE = "forexinsight_dashboard.html"
CLIENTS = set()

# ---------- minimal protobuf decoder for Yahoo's PricingData -----------------
# Yahoo streams base64-encoded protobuf. We only need a handful of fields, so we
# hand-roll the wire-format walk instead of pulling in protoc / a compiled schema.
#   field 1  id            (string)   |  field 8  changePercent (float32)
#   field 2  price         (float32)  |  field 12 change        (float32)
#   field 3  time          (sint64)   |
def _read_varint(b, i):
    shift = result = 0
    while True:
        byte = b[i]; i += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80): return result, i
        shift += 7

def _decode(raw):
    out, i, n = {}, 0, len(raw)
    while i < n:
        tag, i = _read_varint(raw, i)
        field, wire = tag >> 3, tag & 7
        if   wire == 0: out[field], i = _read_varint(raw, i)          # varint
        elif wire == 1: out[field], i = raw[i:i+8], i + 8             # 64-bit
        elif wire == 2:                                               # length-delimited
            ln, i = _read_varint(raw, i); out[field], i = raw[i:i+ln], i + ln
        elif wire == 5: out[field], i = raw[i:i+4], i + 4             # 32-bit
        else: break
    return out

def _f32(b):  return struct.unpack("<f", b)[0] if isinstance(b, (bytes, bytearray)) and len(b) == 4 else None
def _zz(v):   return (v >> 1) ^ -(v & 1)                              # zigzag sint64

def parse_tick(payload_b64):
    d = _decode(base64.b64decode(payload_b64))
    tid = d.get(1)
    idstr = tid.decode("utf-8", "ignore") if isinstance(tid, (bytes, bytearray)) else None
    t = d.get(3); tms = None
    if isinstance(t, int):
        z = _zz(t); tms = z if z > 1e12 else z * 1000                 # normalise to ms
    return {"type": "tick", "id": idstr, "price": _f32(d.get(2)),
            "change": _f32(d.get(12)), "changePct": _f32(d.get(8)), "time": tms}

# ---------- HTTP on the same port (dashboard + health check) -----------------
# Render is an HTTP web service: it health-checks the port and routes browser traffic
# to it. We serve BOTH here — a plain HTTP GET gets the freshly-rebuilt dashboard (so
# `location.reload()` after a re-analysis picks up updated gates), a real WebSocket
# upgrade falls through to the WS handshake below.
def _http_response(status, body, content_type="text/plain; charset=utf-8"):
    if isinstance(body, str): body = body.encode("utf-8")
    headers = Headers()
    headers["Content-Type"]  = content_type
    headers["Content-Length"] = str(len(body))
    headers["Cache-Control"]  = "no-store"   # always hand back the latest rebuild
    return Response(status, http.HTTPStatus(status).phrase, headers, body)

def process_request(connection, request):
    # Let genuine WebSocket upgrades through to the WS handshake (register()).
    if (request.headers.get("Upgrade") or "").lower() == "websocket":
        return None
    path = request.path.split("?", 1)[0]
    if path in ("/healthz", "/health"):
        return _http_response(200, "ok")
    # Any other plain HTTP GET → serve the current dashboard (rebuilt each analysis loop).
    try:
        with open(DASHBOARD_FILE, "rb") as fh:
            return _http_response(200, fh.read(), "text/html; charset=utf-8")
    except FileNotFoundError:
        return _http_response(200, "ForexInsight live bridge up — dashboard not built yet.")

# ---------- local WebSocket server (browser side) ----------------------------
async def register(ws):
    CLIENTS.add(ws)
    print(f"[live] dashboard connected ({len(CLIENTS)} client(s))")
    try:
        await ws.wait_closed()
    finally:
        CLIENTS.discard(ws)
        print(f"[live] dashboard disconnected ({len(CLIENTS)} client(s))")

async def broadcast(obj):
    if not CLIENTS: return
    msg = json.dumps(obj); dead = []
    for ws in list(CLIENTS):
        try: await ws.send(msg)
        except Exception: dead.append(ws)
    for ws in dead: CLIENTS.discard(ws)

# ---------- upstream: Yahoo streaming WebSocket ------------------------------
async def yahoo_stream(tickers):
    while True:
        try:
            async with websockets.connect(YF_WS, ping_interval=20, max_size=None) as up:
                await up.send(json.dumps({"subscribe": tickers}))
                print(f"[live] subscribed to {len(tickers)}: {', '.join(tickers)}")
                async for raw in up:
                    if isinstance(raw, (bytes, bytearray)): raw = raw.decode("utf-8", "ignore")
                    s = raw.strip()
                    payload = None
                    if s.startswith("{"):                              # v2 frames wrap the b64 in JSON
                        try: payload = (json.loads(s).get("message") or json.loads(s).get("data"))
                        except Exception: payload = None
                    else:
                        payload = s                                    # classic frames are raw b64
                    if not payload: continue
                    try: tick = parse_tick(payload)
                    except Exception: continue
                    if tick.get("id") and tick.get("price") is not None:
                        await broadcast(tick)
        except Exception as e:
            print(f"[live] yahoo stream dropped ({e}) — reconnecting in 3s")
            await asyncio.sleep(3)

# ---------- continuous full re-analysis loop --------------------------------
async def _run(argv):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, *argv,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    await proc.communicate()
    return proc.returncode

async def reanalyze_loop(min_interval, account, risk):
    loop = asyncio.get_event_loop()
    while True:
        t0 = loop.time()
        await broadcast({"type": "status", "text": "⏳ re-analyzing (full 10-step)…"})
        try:
            await _run(["run_all.py", "--account", account, "--risk", risk])
            await _run(["run_all.py", "--intraday", "--account", account, "--risk", risk])
            await _run(["11_build_frontend.py"])
            gen = dt.datetime.now().strftime("%H:%M:%S")
            print(f"[live] full re-analysis complete @ {gen}")
            await broadcast({"type": "rebuilt", "generated": gen})
        except Exception as e:
            print(f"[live] re-analysis error: {e}")
            await broadcast({"type": "status", "text": "re-analysis error — see server log"})
        wait = max(0.0, min_interval - (loop.time() - t0))
        if wait: await asyncio.sleep(wait)

# ---------- subscription list ------------------------------------------------
def collect_tickers():
    """Prefer the exact Yahoo tickers the last scan analysed, so live ticks join back
    to the dashboard rows/cards by id."""
    tkrs = set()
    for f in ("scan_results.json", "scan_results_intraday.json"):
        try:
            for a in (json.load(open(f)).get("assets") or []):
                t = ((a.get("steps") or {}).get("step10_plan.json") or {}).get("ticker")
                if t: tkrs.add(t)
        except Exception: pass
    return sorted(tkrs)

def norm(sym):
    s = sym.upper()
    return s if ("=" in s or "^" in s or "." in s) else f"{s}=X"

# ---------- main -------------------------------------------------------------
async def main():
    argv = sys.argv[1:]
    no_open = "--no-open" in argv
    no_re   = "--no-reanalyze" in argv
    port, min_interval, account, risk = int(os.environ.get("PORT", 8765)), 30.0, "100", "1"
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--port" and i + 1 < len(argv): port = int(argv[i + 1]); argv[i + 1] = "--_x"
        elif a == "--min-interval" and i + 1 < len(argv): min_interval = float(argv[i + 1]); argv[i + 1] = "--_x"
        elif a == "--account" and i + 1 < len(argv): account = argv[i + 1]; argv[i + 1] = "--_x"
        elif a == "--risk" and i + 1 < len(argv): risk = argv[i + 1]; argv[i + 1] = "--_x"
        i += 1
    syms = [x for x in argv if not x.startswith("--")]
    tickers = [norm(s) for s in syms] if syms else (collect_tickers() or [norm(s) for s in DEFAULT])

    # Rebuild first so the opened dashboard has the live client baked in, then open it.
    await _run(["11_build_frontend.py"])
    if not no_open:
        webbrowser.open("file://" + os.path.abspath("forexinsight_dashboard.html"))
        print("[live] opened dashboard")

    # Bind 0.0.0.0 so cloud hosts (Render, etc.) can detect/route the open port.
    # Locally this still accepts ws://localhost:PORT connections.
    host = os.environ.get("HOST", "0.0.0.0")
    await websockets.serve(register, host, port, process_request=process_request)
    print(f"[live] WebSocket + HTTP bridge listening on {host}:{port}")
    print(f"[live] re-analysis: {'OFF' if no_re else f'every >= {min_interval:.0f}s (account=${account} risk={risk}%)'}")
    print("[live] Ctrl+C to stop.")

    tasks = [yahoo_stream(tickers)]
    if not no_re: tasks.append(reanalyze_loop(min_interval, account, risk))
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[live] stopped.")
