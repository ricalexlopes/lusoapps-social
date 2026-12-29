# FlightHome — New Year's Eve "same sky, one day apart" snapshots (29/12/2026, asked by Ricardo).
# Reads public positions from flighthome.app/api/planes (Data by Airplanes.Live) over 4 regions,
# around local midnight: the night before (30->31/12) and New Year's night (31/12->1/1).
# Publishes nothing; gets no page keys. Results go to nye/<region>-<label>.json (one snapshot per minute).
#
#   python robot/nye.py test                  -> one snapshot of every region now (coverage check)
#   python robot/nye.py window <region>       -> waits for local midnight (if today is a target day) and
#                                                takes a snapshot every minute from -15 to +15 min
import json, math, os, sys, time, urllib.request
from datetime import datetime, timezone, timedelta

API = "https://flighthome.app/api/planes?lat={la}&lon={lo}&r=250"
UA = {"User-Agent": "lusoapps-social nye (+https://flighthome.app)"}

# centres of 250 NM circles; midnight in UTC; days (UTC date of that midnight) -> label
REGIONS = {
    "beijing": {"name": "Beijing time (UTC+8)", "mid_utc_hour": 16,
                "days": {"2026-12-30": "eve", "2026-12-31": "nye"},
                "c": [(39.9, 116.4), (37.5, 112.5), (41.8, 121.0), (36.2, 118.2), (31.2, 121.5),
                      (30.6, 104.1), (23.4, 113.3), (34.3, 108.9), (45.7, 126.6)]},
    "sydney": {"name": "Sydney time (UTC+11)", "mid_utc_hour": 13,
               "days": {"2026-12-30": "eve", "2026-12-31": "nye"},
               "c": [(-33.9, 151.2), (-37.8, 144.9), (-35.3, 149.1), (-42.9, 147.3), (-32.9, 151.7)]},
    "tokyo": {"name": "Tokyo time (UTC+9)", "mid_utc_hour": 15,
              "days": {"2026-12-30": "eve", "2026-12-31": "nye"},
              "c": [(35.6, 139.8), (34.7, 135.4), (33.6, 130.4), (43.0, 141.4), (38.3, 140.9), (26.2, 127.7)]},
    "london": {"name": "London time (UTC+0)", "mid_utc_hour": 0,
               "days": {"2026-12-31": "eve", "2027-01-01": "nye"},
               "c": [(51.5, -0.5), (53.6, -2.4), (56.2, -4.0), (53.3, -7.5), (50.0, -4.5), (58.5, -3.5)]},
    "newyork": {"name": "New York time (UTC-5)", "mid_utc_hour": 5,
                "days": {"2026-12-31": "eve", "2027-01-01": "nye"},
                "c": [(40.7, -74.0), (42.6, -71.0), (38.9, -77.0), (35.3, -80.8), (33.6, -84.4),
                      (28.4, -81.3), (25.9, -80.3), (42.2, -83.3), (39.9, -82.9), (44.8, -69.0)]},
    "la": {"name": "Los Angeles time (UTC-8)", "mid_utc_hour": 8,
           "days": {"2026-12-31": "eve", "2027-01-01": "nye"},
           "c": [(34.0, -118.4), (37.6, -122.4), (45.6, -122.6), (47.4, -122.3), (36.1, -115.2), (40.5, -121.5)]},
}

def fetch(la, lo):
    for k in range(3):
        try:
            req = urllib.request.Request(API.format(la=la, lo=lo), headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            if d.get("ac") or not d.get("error"):
                return d.get("ac", [])
        except Exception as e:
            print("  retry", la, lo, e)
        time.sleep(3 + 3 * k)
    return []

def snapshot(region):
    seen = {}
    for la, lo in REGIONS[region]["c"]:
        for a in fetch(la, lo):
            if a.get("h", "").startswith("~"):  # estimated (ghost) positions: not real reports
                continue
            seen[a["h"]] = {k: a.get(k) for k in ("h", "f", "t", "la", "lo", "al", "g", "s")}
        time.sleep(1.5)
    ac = list(seen.values())
    air = [a for a in ac if not a.get("g") and (a.get("al") or 0) > 500]
    return {"utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "n_all": len(ac), "n_air": len(air), "ac": air}

def save(region, label, snaps):
    os.makedirs("nye", exist_ok=True)
    p = f"nye/{region}-{label}.json"
    json.dump({"region": region, "name": REGIONS[region]["name"], "label": label, "snaps": snaps}, open(p, "w"))
    print("saved", p, [s["n_air"] for s in snaps])

def main():
    mode = sys.argv[1]
    if mode == "test":
        for r in REGIONS:
            s = snapshot(r)
            print(f"{r}: {s['n_air']} airborne / {s['n_all']} total")
            save(r, "test-" + datetime.now(timezone.utc).strftime("%d%H%M"), [s])
        return
    if mode == "probe":  # probe name:lat,lon;lat,lon name2:...  -> coverage of other places
        for spec in sys.argv[2:]:
            name, pts = spec.split(":")
            REGIONS[name] = {"c": [tuple(map(float, p.split(","))) for p in pts.split(";")]}
            s = snapshot(name)
            print(f"{name}: {s['n_air']} airborne / {s['n_all']} total")
        return
    region = sys.argv[2]
    R = REGIONS[region]
    now = datetime.now(timezone.utc)
    # the midnight we are waiting for: the next one at mid_utc_hour within 3 hours
    mid = now.replace(hour=R["mid_utc_hour"], minute=0, second=0, microsecond=0)
    if mid < now - timedelta(minutes=20):
        mid += timedelta(days=1)
    label = R["days"].get(mid.strftime("%Y-%m-%d"))
    if not label or mid - now > timedelta(hours=3):
        print("not a target night:", mid.isoformat()); return
    start = mid - timedelta(minutes=15)
    wait = (start - datetime.now(timezone.utc)).total_seconds()
    if wait > 0:
        print("sleeping", int(wait), "s until", start.isoformat()); time.sleep(wait)
    snaps = []
    t = max(start, datetime.now(timezone.utc).replace(second=0, microsecond=0))
    while t <= mid + timedelta(minutes=15):
        w = (t - datetime.now(timezone.utc)).total_seconds()
        if w > 0: time.sleep(w)
        snaps.append(snapshot(region))
        print(snaps[-1]["utc"], snaps[-1]["n_air"])
        save(region, label, snaps)  # keep what we have even if the job is cut
        t += timedelta(minutes=1)

if __name__ == "__main__":
    main()
