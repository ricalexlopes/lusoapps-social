"""FlightHome — "airport delays right now" post draft (29/12/2026, asked by Ricardo).

Reads flighthome.app/api/wdelays (AeroDataBox airport delays, shared copy, no extra cost) and /api/metar
(aviationweather.gov). Picks the busy airports with the biggest typical departure delay and the most punctual ones,
adds the weather reported at the delayed airports, and writes a DRAFT (image + EN/PT text) for Ricardo to approve:
  out/delays/<stamp>.png, examples/delays-latest.md, examples/delays-latest.json
Publishes nothing. The weather line only says what the airport reports; it never claims it is the cause.
"""
import csv, io, json, os, sys, time, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cards import FH, _fig  # FlightHome colours and figure helper
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://flighthome.app"
UA = {"User-Agent": "lusoapps-social delays (+https://flighthome.app)"}
MIN_FLIGHTS = int(os.environ.get("MIN_FLIGHTS", "40"))  # departures counted in AeroDataBox's window

def get(url, as_text=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        b = r.read()
    return b.decode("utf-8", "replace") if as_text else json.loads(b)

def airports():
    """ICAO -> (name, city, country, iata) from OurAirports (public domain)."""
    txt = get("https://davidmegginson.github.io/ourairports-data/airports.csv", as_text=True)
    out = {}
    for r in csv.DictReader(io.StringIO(txt)):
        icao = r.get("icao_code") or r.get("gps_code") or r.get("ident")
        if icao and len(icao) == 4:
            out[icao] = (r["name"], r.get("municipality") or "", r.get("iso_country") or "", r.get("iata_code") or "")
    return out

WX = [("TS", "thunderstorms", "trovoada"), ("FZ", "freezing conditions", "gelo"), ("SN", "snow", "neve"),
      ("GR", "hail", "granizo"), ("FG", "fog", "nevoeiro"), ("BR", "mist", "neblina"), ("RA", "rain", "chuva"),
      ("DZ", "drizzle", "chuvisco"), ("SQ", "squalls", "rajadas fortes"), ("DS", "dust storm", "tempestade de poeira"),
      ("SS", "sandstorm", "tempestade de areia"), ("HZ", "haze", "bruma")]

def weather(icao):
    """Short EN/PT description of significant weather in the airport's METAR, or None."""
    try:
        m = get(f"{SITE}/api/metar?icao={icao}")
    except Exception:
        return None
    if not m.get("found"):
        return None
    en, pt, wx = [], [], m.get("wx", "")
    for code, e, p in WX:
        if code in wx and e not in en:
            if code == "BR" and "fog" in en: continue
            en.append(e); pt.append(p)
    raw = m.get("raw", "")
    # visibility (statute miles "1/2SM" or metres "0300") — mention only when low
    import re
    vis = None
    mm = re.search(r"\s(\d{4})\s", " " + raw + " ")
    if mm and not re.search(r"\d{4}Z", mm.group(0)):
        v = int(mm.group(1));  vis = v if v < 9999 else None
    sm = re.search(r"\s(M?)(\d+)?\s?(\d/\d)?SM\s", " " + raw + " ")
    if sm:
        whole = float(sm.group(2) or 0); frac = sm.group(3)
        if frac: a, b = frac.split("/"); whole += int(a) / int(b)
        vis = int(whole * 1609)
    wind, gust = m.get("wind") or 0, None
    g = re.search(r"G(\d{2,3})KT", raw)
    if g: gust = int(g.group(1))
    if (gust or 0) >= 35 or wind >= 25:
        en.append(f"strong wind ({gust or wind} kt)"); pt.append(f"vento forte ({gust or wind} nós)")
    cl = re.findall(r"(BKN|OVC|VV)(\d{3})", raw)
    if cl:
        base = min(int(h) * 100 for _, h in cl)
        if base < 1000:
            en.append(f"low cloud ({base} ft)"); pt.append(f"nuvens baixas ({base} pés)")
    if vis is not None and vis < 1500:
        en.append(f"visibility {vis} m"); pt.append(f"visibilidade {vis} m")
    if not en:
        return None
    return ", ".join(en), ", ".join(pt)

NAMES = {"KIAD": "Washington Dulles", "KDCA": "Washington National", "KBWI": "Baltimore", "KJFK": "New York JFK",
         "KLGA": "New York LaGuardia", "KEWR": "Newark", "EGLL": "London Heathrow", "EGKK": "London Gatwick",
         "EGSS": "London Stansted", "LFPG": "Paris CDG", "LFPO": "Paris Orly", "KORD": "Chicago O'Hare",
         "KMDW": "Chicago Midway", "RJTT": "Tokyo Haneda", "RJAA": "Tokyo Narita", "KDFW": "Dallas/Fort Worth",
         "KIAH": "Houston", "KFLL": "Fort Lauderdale", "LIRF": "Rome", "LIMC": "Milan Malpensa", "EDDF": "Frankfurt",
         "EDDM": "Munich", "LEMD": "Madrid", "LEBL": "Barcelona", "LPPT": "Lisbon", "OMDB": "Dubai", "VHHH": "Hong Kong",
         "WSSS": "Singapore", "RPLL": "Manila", "SBGR": "São Paulo", "CYYZ": "Toronto", "RCTP": "Taipei", "RKSI": "Seoul Incheon", "VTBS": "Bangkok",
         "EGGW": "London Luton", "EGLC": "London City", "KSFO": "San Francisco", "KLAX": "Los Angeles"}

def label(icao, ap):
    name, city, cc, iata = ap.get(icao, (icao, "", "", ""))
    short = NAMES.get(icao) or (city.split(" (")[0].split(",")[0].strip() if city else name)
    return f"{short} ({iata or icao})", name

def main():
    d = get(f"{SITE}/api/wdelays")
    age = (time.time() * 1000 - (d.get("t") or 0)) / 60000
    print(f"delay data age: {age:.0f} min, airports: {len(d.get('a', []))}")
    if age > 90:
        print("delay data is old — no draft"); return None
    ap = airports()
    rows = []
    for a in d.get("a", []):
        dep = a.get("dep") or {}
        if (dep.get("n") or 0) < MIN_FLIGHTS or dep.get("med") is None:
            continue
        arr = a.get("arr") or {}
        rows.append({"icao": a["icao"], "n": dep["n"], "med": dep["med"], "cx": dep.get("cx") or 0,
                     "amed": arr.get("med"), "idx": dep.get("idx")})
    if len(rows) < 10:
        print("too few busy airports in the data:", len(rows)); return None
    worst = sorted(rows, key=lambda r: -r["med"])[:5]
    best = sorted([r for r in rows if r["cx"] == 0], key=lambda r: (max(r["med"], 0), -r["n"]))[:6]
    for r in worst:
        r["wx"] = weather(r["icao"]); time.sleep(1)
    stamp = datetime.now(timezone.utc)
    when = stamp.strftime("%-d %b %Y, %H:%M UTC")
    # ---- image
    os.makedirs(os.path.join(ROOT, "out", "delays"), exist_ok=True)
    img = f"out/delays/{stamp.strftime('%Y-%m-%d_%H%M')}.png"
    fig = _fig(FH["paper"])
    ax = fig.add_axes([0, 0, 1, 1]); ax.axis("off"); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.add_patch(FancyBboxPatch((0, 0.86), 1, 0.14, boxstyle="square,pad=0", color=FH["navy"]))
    ax.text(0.06, 0.95, "FlightHome", color="white", fontsize=30, fontweight="bold", va="center")
    ax.text(0.06, 0.895, "Airport delays right now", color="#FFD8C2", fontsize=21, fontweight="bold", va="center")
    ax.text(0.94, 0.95, when, color="white", fontsize=14, ha="right", va="center")
    def val(r):
        return f"+{r['med']} min" if r["med"] > 0 else "on time"
    # biggest delays: one row each (taller when there is a weather line)
    y = 0.815
    ax.text(0.06, y, "Biggest delays", color="#C0392B", fontsize=22, fontweight="bold", va="center"); y -= 0.035
    for r in worst:
        h = 0.072 if r.get("wx") else 0.056
        ax.add_patch(FancyBboxPatch((0.06, y - h), 0.88, h, boxstyle="round,pad=0,rounding_size=0.012", fc="white", ec=FH["line"]))
        ty = y - (0.024 if r.get("wx") else h / 2)
        ax.text(0.09, ty, label(r["icao"], ap)[0], color=FH["navy"], fontsize=19, fontweight="bold", va="center")
        ax.text(0.91, ty, val(r), color="#C0392B", fontsize=19, fontweight="bold", ha="right", va="center")
        if r.get("wx"):
            ax.text(0.09, y - 0.054, "Weather now: " + r["wx"][0], color=FH["muted"], fontsize=13.5, va="center")
        y -= h + 0.01
    # most on time: two columns
    y -= 0.03
    ax.text(0.06, y, "Most on time", color=FH["green"], fontsize=22, fontweight="bold", va="center"); y -= 0.035
    for i, r in enumerate(best[:6]):
        x = 0.06 if i % 2 == 0 else 0.51
        yy = y - (i // 2) * 0.064
        ax.add_patch(FancyBboxPatch((x, yy - 0.054), 0.43, 0.054, boxstyle="round,pad=0,rounding_size=0.012", fc="white", ec=FH["line"]))
        ax.text(x + 0.025, yy - 0.027, label(r["icao"], ap)[0], color=FH["navy"], fontsize=15.5, fontweight="bold", va="center")
        ax.text(x + 0.41, yy - 0.027, val(r), color=FH["green"], fontsize=14, fontweight="bold", ha="right", va="center")
    ax.text(0.06, 0.07, "flighthome.app", color=FH["orange"], fontsize=22, fontweight="bold", va="center")
    ax.text(0.06, 0.035, f"Typical (median) departure delay, busy airports ({MIN_FLIGHTS}+ departures). "
            "Delay data: AeroDataBox · Weather: METAR (aviationweather.gov)", color=FH["muted"], fontsize=10, va="center")
    fig.savefig(os.path.join(ROOT, img), dpi=100, facecolor=fig.get_facecolor()); plt.close(fig)
    # ---- text (EN first, then PT)
    def line_en(r):
        lab, _ = label(r["icao"], ap); s = f"• {lab}: departures +{r['med']} min typical"
        if r["cx"]: s += f", {r['cx']} cancelled"
        if r.get("wx"): s += f" — weather at the airport: {r['wx'][0]}"
        return s
    def line_pt(r):
        lab, _ = label(r["icao"], ap); s = f"• {lab}: partidas com +{r['med']} min de atraso típico"
        if r["cx"]: s += f", {r['cx']} cancelados"
        if r.get("wx"): s += f" — tempo no aeroporto: {r['wx'][1]}"
        return s
    best_en = ", ".join(label(r["icao"], ap)[0] for r in best)
    wx_any = any(r.get("wx") for r in worst)
    en = ("Airport delays right now ✈️⏱️\n" + "\n".join(line_en(r) for r in worst) +
          f"\nMost on time: {best_en}.\n" +
          ("Weather is part of the story at some of these airports. " if wx_any else
           "No significant weather at the most delayed airports — knock-on delays travel through the network. ") +
          "Check any airport's board and delays live in FlightHome — flighthome.app")
    pt = ("Atrasos nos aeroportos neste momento ✈️⏱️\n" + "\n".join(line_pt(r) for r in worst) +
          f"\nMais pontuais: {best_en}.\n" +
          ("O tempo faz parte da história em alguns destes aeroportos. " if wx_any else
           "Sem mau tempo relevante nos aeroportos com mais atrasos — os atrasos propagam-se pela rede. ") +
          "Vê os quadros e atrasos de qualquer aeroporto ao vivo na FlightHome — flighthome.app")
    text = en + "\n\n" + pt + "\n\nDelay data: AeroDataBox · Weather: METAR"
    draft = {"brand": "flighthome", "image": img, "text": text, "data": {"utc": stamp.isoformat(timespec="minutes"),
             "min_flights": MIN_FLIGHTS, "worst": worst, "best": best, "busy_airports": len(rows)}}
    json.dump(draft, open(os.path.join(ROOT, "examples", "delays-latest.json"), "w"), ensure_ascii=False, indent=1)
    open(os.path.join(ROOT, "examples", "delays-latest.md"), "w").write(f"# Delays draft {when}\n\n![]({'../' + img})\n\n```\n{text}\n```\n")
    print(text)
    return {"draft": draft, "rows": rows, "stamp": stamp}

# ---- automatic posting (Ricardo 29/12: Mon/Wed/Fri + bad days, published automatically)
STATE = os.path.join(ROOT, "examples", "delays-state.json")

def bad_day(rows):
    """A really bad moment: a busy airport with 1 h+ typical delay, or 3+ airports with 45 min+."""
    big = [r for r in rows if r["n"] >= 60 and r["med"] >= 60]
    many = [r for r in rows if r["med"] >= 45]
    return bool(big) or len(many) >= 3

def auto(kind):
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    now = datetime.now(timezone.utc)
    last = datetime.fromisoformat(st["last"]) if st.get("last") else None
    hours = (now - last).total_seconds() / 3600 if last else 999
    res = main()
    if not isinstance(res, dict):
        print("no draft"); return 0
    if len(res["rows"]) < 50:
        print("too few airports in the data — not posting"); return 0
    if kind == "scheduled":
        go = hours >= 12
    else:
        go = bad_day(res["rows"]) and hours >= 8 and st.get("extra_day") != now.strftime("%Y-%m-%d")
        if go: st["extra_day"] = now.strftime("%Y-%m-%d")
    print("post:", go, "| hours since last:", round(hours, 1))
    if not go:
        try: os.remove(os.path.join(ROOT, res["draft"]["image"]))  # no post -> keep the repository small
        except OSError: pass
        if kind == "check": json.dump(st, open(STATE, "w"), indent=1)
        return 0
    name = "approved/delays-" + res["stamp"].strftime("%Y%m%d-%H%M") + ".json"
    d = dict(res["draft"]); d.pop("data", None)
    json.dump(d, open(os.path.join(ROOT, name), "w"), ensure_ascii=False, indent=1)
    st["last"] = now.isoformat(timespec="minutes")
    json.dump(st, open(STATE, "w"), indent=1)
    print("queued", name)
    return 0

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("scheduled", "check"):
        sys.exit(auto(sys.argv[1]))
    r = main()
    sys.exit(0 if isinstance(r, dict) else 1)
