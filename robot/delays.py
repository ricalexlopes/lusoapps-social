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
    if vis is not None and vis < 1500:
        en.append(f"visibility {vis} m"); pt.append(f"visibilidade {vis} m")
    if not en:
        return None
    return ", ".join(en), ", ".join(pt)

def label(icao, ap):
    name, city, cc, iata = ap.get(icao, (icao, "", "", ""))
    short = city or name
    return f"{short} ({iata or icao})", name

def main():
    d = get(f"{SITE}/api/wdelays")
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
        print("too few busy airports in the data:", len(rows)); return 1
    worst = sorted(rows, key=lambda r: -r["med"])[:5]
    best = sorted([r for r in rows if r["cx"] == 0], key=lambda r: (r["med"], -r["n"]))[:5]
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
    def block(y, title, color, items, delayed):
        ax.text(0.06, y, title, color=color, fontsize=22, fontweight="bold", va="center"); y -= 0.055
        for r in items:
            lab, _ = label(r["icao"], ap)
            ax.add_patch(FancyBboxPatch((0.06, y - 0.03), 0.88, 0.058 if not (delayed and r.get("wx")) else 0.072,
                                        boxstyle="round,pad=0.004,rounding_size=0.012", color="white", ec=FH["line"]))
            ax.text(0.09, y + (0.006 if delayed and r.get("wx") else 0), lab, color=FH["navy"], fontsize=19, fontweight="bold", va="center")
            v = f"+{r['med']} min" if r["med"] > 0 else ("on time" if r["med"] >= -1 else f"{r['med']} min")
            ax.text(0.91, y + (0.006 if delayed and r.get("wx") else 0), v, color=color, fontsize=19, fontweight="bold", ha="right", va="center")
            if delayed and r.get("wx"):
                ax.text(0.09, y - 0.022, "Weather now: " + r["wx"][0], color=FH["muted"], fontsize=13.5, va="center")
            y -= 0.085 if delayed and r.get("wx") else 0.07
        return y
    y = block(0.81, "Biggest delays", "#C0392B", worst, True)
    block(y - 0.02, "Most on time", FH["green"], best, False)
    ax.text(0.06, 0.07, "flighthome.app", color=FH["orange"], fontsize=22, fontweight="bold", va="center")
    ax.text(0.06, 0.035, f"Typical (median) departure delay, busy airports ({MIN_FLIGHTS}+ departures). "
            "Delay data: AeroDataBox · Weather: METAR (aviationweather.gov)", color=FH["muted"], fontsize=10.5, va="center")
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
    return 0

if __name__ == "__main__":
    sys.exit(main())
