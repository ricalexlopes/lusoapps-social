# FlightHome — whole-world snapshots for the New Year globe timelapse (31/12/2026, asked by Ricardo).
# Reads public positions from flighthome.app/api/planes (Data by Airplanes.Live). Publishes nothing, uses no keys.
#   worldtest -> one scan of the whole world now; also writes which areas have aircraft (nye/world-cells.json)
#   world     -> 1/1/2027 04:00-06:00 UTC (New York midnight = 05:00), one scan every 5 minutes
# Gentle on the app's server: ~1.6 requests a second, pauses at the first refusal and gives up after a few.
# The grid is shifted a little on every scan, so no area is asked with the same centre within 15 minutes
# (a repeated centre would make the app store "estimated" aircraft).
import gzip, json, math, os, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

API = "https://flighthome.app/api/planes?lat={la}&lon={lo}&r=250"
UA = {"User-Agent": "lusoapps-social globe (+https://flighthome.app)"}
RATE, R_DEG = 1.6, 225 / 60.0        # requests per second; radius used for the grid (250 NM minus the shift)
SHIFT = [(0, 0), (0.5, 0.5), (-0.5, 0.5), (0.5, -0.5), (-0.5, -0.5)]
utc = lambda: datetime.now(timezone.utc)
lock, state = threading.Lock(), {"next": 0.0, "bad": 0, "stop": False}

def grid():
    out, row, la = [], 0, -54.0
    while la <= 74:
        n = max(1, math.ceil(360 * math.cos(math.radians(la)) / (R_DEG * math.sqrt(3))))
        for i in range(n):
            out.append((round(la, 1), round(((i + (row % 2) / 2) * 360 / n + 180) % 360 - 180, 1)))
        la += R_DEG * 1.5; row += 1
    return out

def fetch(c):
    if state["stop"]: return c, None
    with lock:
        w = state["next"] - time.time(); state["next"] = max(time.time(), state["next"]) + 1 / RATE
    if w > 0: time.sleep(w)
    try:
        with urllib.request.urlopen(urllib.request.Request(API.format(la=c[0], lo=c[1]), headers=UA), timeout=30) as r:
            d = json.load(r)
        if d.get("error") or d.get("src") == "flyitaly": raise RuntimeError(d.get("why") or "plan B answering")
        return c, d["ac"]
    except Exception as e:
        with lock:
            state["bad"] += 1; state["next"] = time.time() + 20
            print("  refused/failed", c, str(e)[:120], flush=True)
            if state["bad"] >= 12: state["stop"] = True; print("too many failures: stopping", flush=True)
        return c, None

def scan(cells, k=0):
    a, b = SHIFT[k % len(SHIFT)]; seen, busy, t0 = {}, [], utc()
    shifted = [(max(-89, la + a), (lo + b + 180) % 360 - 180) for la, lo in cells]
    with ThreadPoolExecutor(3) as ex:
        for c0, (c, ac) in zip(cells, ex.map(fetch, shifted)):
            if not ac: continue
            busy.append(c0)
            for x in ac:
                if str(x.get("h", "~")).startswith("~") or x.get("e") or x.get("g") or (x.get("al") or 0) <= 500: continue
                seen[x["h"]] = [x["h"], x.get("t") or "", round(x["la"], 3), round(x["lo"], 3), x["al"], x.get("k") or 0, x.get("s") or 0]
    return {"utc": t0.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": utc().strftime("%H:%M:%S"), "n_air": len(seen), "ac": list(seen.values())}, busy

def save(name, snaps):
    os.makedirs("nye", exist_ok=True)
    with gzip.open(f"nye/{name}.json.gz", "wt") as f:
        json.dump({"fields": ["hex", "type", "lat", "lon", "alt_ft", "track", "speed_kt"], "snaps": snaps}, f, separators=(",", ":"))

def main(mode):
    if mode == "worldtest":
        g = grid(); print(len(g), "areas", flush=True); s, busy = scan(g)
        print(s["utc"], s["end"], s["n_air"], "aircraft;", len(busy), "areas with aircraft; failures", state["bad"])
        save("world-test", [s]); json.dump(busy, open("nye/world-cells.json", "w")); return
    start, end = datetime(2027, 1, 1, 4, 0, tzinfo=timezone.utc), datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    if not (start - timedelta(hours=1, minutes=15) < utc() < end): print("not the right time"); return
    busy = [tuple(c) for c in json.load(open("nye/world-cells.json"))]
    near = lambda p, q: abs(p[0] - q[0]) < 6 and abs((p[1] - q[1] + 180) % 360 - 180) * math.cos(math.radians(p[0])) < 7
    score = lambda c: sum(near(c, b) for b in busy)
    extra = sorted((c for c in grid() if c not in set(busy) and score(c)), key=lambda c: -score(c))  # beside the busy areas
    cells = (busy + extra)[:440]
    print(len(cells), "areas", flush=True)
    snaps, t, k = [], start, 0
    while t < utc() - timedelta(minutes=1): t += timedelta(minutes=5)
    while t <= end and not state["stop"]:
        w = (t - utc()).total_seconds()
        if w > 0: time.sleep(w)
        s, _ = scan(cells, k); snaps.append(s); k += 1; state["bad"] = max(0, state["bad"] - 3)
        print(s["utc"], s["end"], s["n_air"], flush=True); save("world-nye", snaps)
        t += timedelta(minutes=5)
