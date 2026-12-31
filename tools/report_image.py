"""Daily shareable report image: today's plays (Arizona times), plus each tier's rule,
backtest record and last-7-days record (graded from the locked morning plays).

    python tools/report_image.py            # today
    python tools/report_image.py 2026-12-21 # a given day
Writes output/report_YYYYMMDD.png
"""
from __future__ import annotations
import csv
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cbb_consensus as c  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

OUT = ROOT / "output"

# Frozen backtests (current rules, all graded games through Dec 20, morning lines)
SYSTEM = [
    ("A", "Road dog of 14 or less; Torvik AND Massey both 1.5+ pts on the dog; line hasn't moved 2+ to the favorite",
     "46-20 (70%)"),
    ("B", "Road dog of 14 or less; line has moved toward the dog since it opened; Torvik leans 1.5+ to the "
     "favorite (Torvik-vs). Half stake", "49-28 (64%)"),
    ("B watch", "Same line move, but Torvik not leaning favorite. 13-19 live since Dec 15, so tracking only, no bet",
     "51-35 (59%)"),
    ("Short dog", "Test: road dog of 3 or less, line not moved toward the favorite. Tracking, not a bet yet",
     "101-58 (64%)"),
    ("Late add", "Not a play in the morning; line moved into a play later in the day", "new"),
    ("Skip", "Road dog whose line moved 2+ toward the favorite. Don't bet", "56-68 (45%)"),
]


def home_pts(s: str, home: str):
    """'Team -4.5' -> home spread (negative = home favored); None if blank."""
    s = (s or "").strip()
    if not s:
        return None
    team, _, v = s.rpartition(" ")
    try:
        v = float(v)
    except ValueError:
        return 0.0 if "PK" in s.upper() else None
    return v if team == home else -v


def torvik_vs(r: dict) -> bool:
    """B play where Torvik leans 1.5+ toward the home favorite vs the market (the old B-)."""
    ml, tl = home_pts(r.get("Market spread"), r["Home"]), home_pts(r.get("Bart Torvik"), r["Home"])
    return ml is not None and tl is not None and tl - ml <= -1.5


def font(bold: bool, size: int):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else ""),
              "/usr/share/fonts/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else "")):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def az(start: str) -> str:
    try:
        t = dt.datetime.strptime(start.strip(), "%I:%M %p") + dt.timedelta(hours=1)
        return t.strftime("%-I:%M %p")
    except ValueError:
        return start


def last7(day: dt.date, days: int = 7) -> dict:
    """W-L per tier over the 7 days before `day`, from the locked morning plays."""
    lo = (day - dt.timedelta(days=days)).isoformat()
    hi = (day - dt.timedelta(days=1)).isoformat()
    rec: dict[str, list[int]] = {}
    log = OUT / "results_log.csv"
    if not log.exists():
        return rec
    for r in csv.DictReader(open(log, newline="", encoding="utf-8")):
        if not (lo <= r["date"] <= hi and r.get("home_score") and r.get("mkt_line")):
            continue
        sc = {r["home"]: float(r["home_score"]), r["away"]: float(r["away_score"])}
        ml = float(r["mkt_line"])
        ol = float(r["open_line"]) if r.get("open_line") else None
        if -3 <= ml < 0 and (ol is None or ol - ml <= 0):        # short-dog rule
            res = sc[r["home"]] - sc[r["away"]] + ml
            if res:
                b = rec.setdefault("Short dog", [0, 0]); b[0] += res < 0; b[1] += res > 0
        lk = c._locks(r["date"])
        if not lk:
            continue
        key = frozenset((r["away"], r["home"]))
        for src, name in ((lk["locked"], None), (lk["adds"], "Late add")):
            e = src.get(key)
            if not e or not e.get("tier") or e.get("dog") not in sc:
                continue
            opp = next(t for t in sc if t != e["dog"])
            pts = e["pts"] if e["tier"] != "SKIP" else (-ml if e["dog"] == r["away"] else ml)
            m = sc[e["dog"]] - sc[opp] + pts
            if m:
                tier = name or {"SKIP": "Skip", "B-": "B", "BW": "B watch"}.get(e["tier"], e["tier"])
                if tier == "B" and e["tier"] == "B" and not (e["dog"] == r["away"] and r.get("torvik_line")
                                                              and float(r["torvik_line"]) - ml <= -1.5):
                    tier = "B watch"          # old regular B counts as B watch in the last-7 record
                b = rec.setdefault(tier, [0, 0]); b[0] += m > 0; b[1] += m < 0
                if tier == "B" and e["dog"] == r["away"] and r.get("torvik_line") \
                        and float(r["torvik_line"]) - ml <= -1.5:
                    b = rec.setdefault("Bsub", [0, 0]); b[0] += m > 0; b[1] += m < 0
    return rec


def season(day: dt.date) -> dict:
    """Each tier's record under TODAY's rules, re-run over every graded game before `day`
    (morning lines). Updates every day."""
    rec: dict[str, list[int]] = {}
    log = OUT / "results_log.csv"
    if not log.exists():
        return rec
    hi = (day - dt.timedelta(days=1)).isoformat()
    for r in csv.DictReader(open(log, newline="", encoding="utf-8")):
        if r["date"] > hi or not (r.get("home_score") and r.get("mkt_line")):
            continue
        ml = float(r["mkt_line"])
        res = float(r["home_score"]) - float(r["away_score"]) + ml      # >0 home covers
        if res == 0:
            continue
        ol = float(r["open_line"]) if r.get("open_line") else None
        t = c.play_tier(r["mkt_line"], r.get("torvik_line"), r.get("massey_line"), r.get("open_line"))
        name = {"A": "A", "B": "B", "BW": "B watch", "SKIP": "Skip"}.get(t)
        if name:
            b = rec.setdefault(name, [0, 0]); b[0] += res < 0; b[1] += res > 0
        if -3 <= ml < 0 and (ol is None or ol - ml <= 0):
            b = rec.setdefault("Short dog", [0, 0]); b[0] += res < 0; b[1] += res > 0
    return rec


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out, line = [], ""
    for w in text.split():
        t = (line + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            line = t
        else:
            out.append(line); line = w
    return out + [line] if line else out


def main(argv=None):
    argv = argv or sys.argv[1:]
    day = dt.date.fromisoformat(argv[0]) if argv else dt.date.today()
    sheet = OUT / f"cbb_consensus_{day:%Y%m%d}.csv"
    rows = list(csv.DictReader(open(sheet, newline="", encoding="utf-8")))
    order = {"A": 0, "ADD": 1, "B": 2, "B-": 3, "skip": 5}
    plays = []
    for r in rows:
        pl = (r.get("Play") or "").strip()
        sd = (r.get("Short-dog test") or "").strip()
        if pl:
            if pl.startswith("ADD"):
                tier, txt = "Late add", pl.split(": ", 1)[1].split(" (line moved")[0]
            elif pl.startswith("skip"):
                tier, txt = "Skip", pl[5:].split(" (line moved")[0]
            else:
                tier, txt = pl.split(": ", 1)
                tier = {"B-": "B", "BW": "B watch"}.get(tier, tier)
                if tier == "B" and not torvik_vs(r):
                    tier = "B watch"
            plays.append((tier, txt, r))
        elif sd:
            plays.append(("Short dog", sd, r))
    rank = {"A": 0, "Late add": 1, "B": 2, "B watch": 3, "Short dog": 4, "Skip": 5}
    plays.sort(key=lambda p: (rank.get(p[0], 9), dt.datetime.strptime(az(p[2].get("Start") or "11:59 PM"), "%I:%M %p")
                              if (p[2].get("Start") or "").strip() else dt.datetime.max))
    l7 = last7(day)
    ssn = season(day)
    ssn['Late add'] = last7(day, 400).get('Late add', [0, 0])

    W, pad = 1500, 40
    colors = {"A": ("#1f9d55", "white"), "B": ("#dff5e8", "#11683a"), "B-": ("#eef2f7", "#475569"),
              "Short dog": ("#e3edff", "#1d4ea8"), "B watch": ("#f1f1f1", "#666"), "Late add": ("#fff3cd", "#7a5b00"), "Skip": ("#f8e1e1", "#8a2a2a")}
    F = font
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    sys_rows = [(n, wrap(probe, txt, F(False, 21), 640), bt) for n, txt, bt in SYSTEM]
    rh = 58
    H = 150 + rh * (len(plays) + 1) + 110 + sum(30 * len(w) + 26 for _, w, _ in sys_rows) + rh + 70
    im = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(im)
    d.text((pad, 36), f"CBB Plays · {day:%a %b} {day.day}", font=F(True, 44), fill="#111")
    d.text((pad, 96), "Arizona times · locked at the morning run", font=F(False, 25), fill="#777")

    cols = [pad, 230, 700, 1180]
    y = 150
    d.rectangle((30, y, W - 30, y + rh), fill="#1f2937")
    for x, t in zip(cols, ["Tier", "Play", "Opponent", "Time"]):
        d.text((x, y + 15), t, font=F(True, 25), fill="white")
    if not plays:
        y += rh; d.text((pad, y + 15), "No plays today", font=F(False, 26), fill="#444")
    for i, (tier, txt, r) in enumerate(plays):
        y = 150 + rh * (i + 1)
        if i % 2:
            d.rectangle((30, y, W - 30, y + rh), fill="#f7f7f8")
        bg, fg = colors.get(tier, ("#eee", "#333"))
        d.rounded_rectangle((cols[0] - 6, y + 10, cols[0] + 170, y + rh - 10), radius=9, fill=bg)
        d.text((cols[0] + 6, y + 15), tier, font=F(True, 22), fill=fg)
        dog = txt if tier == "Skip" else txt.rpartition(" ")[0]
        opp = r["Home"] if dog == r["Away"] else r["Away"]
        d.text((cols[1], y + 13), txt, font=F(tier == "A", 26), fill="#111")
        if False and tier == "B" and torvik_vs(r):
            x0 = cols[1] + d.textlength(txt, font=F(False, 26)) + 14
            d.rounded_rectangle((x0, y + 14, x0 + 118, y + 44), radius=7, fill="#fde8d8")
            d.text((x0 + 8, y + 18), "Torvik-vs", font=F(True, 18), fill="#9a3412")
        d.text((cols[2], y + 15), ("at " if dog == r["Away"] else "vs ") + opp, font=F(False, 24), fill="#444")
        d.text((cols[3], y + 15), az(r.get("Start") or ""), font=F(False, 24), fill="#444")

    y = 150 + rh * (max(len(plays), 1) + 1) + 40
    d.text((pad, y), "The system", font=F(True, 30), fill="#111")
    y += 50
    scol = [pad, 230, 900, 1180]
    d.rectangle((30, y, W - 30, y + 46), fill="#1f2937")
    for x, t in zip(scol, ["Tier", "Rule", "Season", "Last 7 days"]):
        d.text((x, y + 10), t, font=F(True, 22), fill="white")
    y += 46
    for i, (n, lines, bt) in enumerate(sys_rows):
        h = 30 * len(lines) + 26
        if i % 2:
            d.rectangle((30, y, W - 30, y + h), fill="#f7f7f8")
        bg, fg = colors[n]
        d.rounded_rectangle((scol[0] - 6, y + 10, scol[0] + 170, y + 46), radius=9, fill=bg)
        d.text((scol[0] + 6, y + 14), n, font=F(True, 21), fill=fg)
        for j, ln in enumerate(lines):
            d.text((scol[1], y + 13 + 30 * j), ln, font=F(False, 21), fill="#333")
        sw_, sl_ = ssn.get(n, (0, 0))
        d.text((scol[2], y + 13), f"{sw_}-{sl_} ({100 * sw_ / (sw_ + sl_):.0f}%)" if sw_ + sl_ else bt,
               font=F(False, 22), fill="#333")
        w_, l_ = l7.get(n, (0, 0))
        d.text((scol[3], y + 13), f"{w_}-{l_} ({100 * w_ / (w_ + l_):.0f}%)" if w_ + l_ else "–",
               font=F(n == "A", 22), fill="#333")
        if False and n == "B" and l7.get("Bsub"):
            sw, sl = l7["Bsub"]
            d.text((scol[3], y + 43), f"Torvik-vs: {sw}-{sl}", font=F(False, 19), fill="#777")
            d.text((scol[2], y + 43), "Torvik-vs: 49-28", font=F(False, 19), fill="#777")
        y += h
    d.text((pad, y + 18), "Season: today's rules on every graded game since Nov 5, morning line, updated daily. "
           "Last 7 days: plays as sent. Need 52.4%.", font=F(False, 19), fill="#888")
    out = OUT / f"report_{day:%Y%m%d}.png"
    im.crop((0, 0, W, y + 60)).save(out)
    print(f"report -> {out.name}")


if __name__ == "__main__":
    main()
