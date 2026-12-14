"""Render the sea ice figures for the research piece, straight from the archive.

Two figures, two different jobs:
  1. change over time, two series  -> line
  2. a count per year, one series  -> bar

Palette validated against a dark surface with the dataviz validator:
all six checks pass, worst adjacent CVD deltaE 20.4 protan.
"""
import sqlite3, os

ARCTIC, ANTARCTIC = "#c4862f", "#3aa0c9"
INK, DIM, FAINT = "#f0e8d8", "rgba(240,232,216,0.62)", "rgba(240,232,216,0.30)"
GRID = "rgba(240,232,216,0.09)"
FONT = "'Inter',system-ui,sans-serif"
MONO = "'JetBrains Mono','SF Mono',monospace"

DB = os.path.join(os.path.dirname(__file__), "..", "data", "ocean.sqlite")
OUT = "/Users/kayla/solaris-ocean/public/research"


MIN_DAYS_PER_MONTH = 10


def annual(db, hemi):
    """Annual mean as the mean of the twelve monthly means.

    NSIDC sampled every other day from 1978 to 1987, and the SMMR to SSM/I
    transition leaves December 1987 with two days. A naive mean over whatever
    days exist put 1987 at 12.902 against neighbours near 11.1, which is an
    artifact of when the satellite was looking, not a fact about the ice.
    Averaging months first removes the sampling bias. A year still missing a
    month, or holding a month with fewer than ten days, is returned as None so
    the line breaks there instead of drawing through a gap.
    """
    out = []
    for y in range(1979, 2027):
        rows = db.execute("""
            SELECT substr(day,6,2) m, AVG(extent_m_km2), COUNT(*)
            FROM sea_ice WHERE hemisphere=? AND substr(day,1,4)=?
            GROUP BY m""", (hemi, str(y))).fetchall()
        if len(rows) < 12 or min(r[2] for r in rows) < MIN_DAYS_PER_MONTH:
            out.append((y, None))
        else:
            out.append((y, sum(r[1] for r in rows) / 12.0))
    return out


def both_low(db):
    rows = dict(db.execute("""
        SELECT CAST(substr(a.day,1,4) AS INT) y, COUNT(*) FROM sea_ice a
        JOIN sea_ice b ON a.day=b.day
        WHERE a.hemisphere='arctic' AND b.hemisphere='antarctic'
          AND a.anomaly < -1.0 AND b.anomaly < -1.0
        GROUP BY y""").fetchall())
    return [(y, rows.get(y, 0)) for y in range(1979, 2027)]


def fig1(db):
    W, H = 900, 450
    L, R, T, B = 58, 112, 30, 62
    ar, an = annual(db, "arctic"), annual(db, "antarctic")
    ys = [v for _, v in ar + an if v is not None]
    lo, hi = min(ys) - 0.35, max(ys) + 0.35
    x = lambda y: L + (y - 1979) / (2026 - 1979) * (W - L - R)
    yy = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)

    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
         f'role="img" aria-label="Annual mean sea ice extent, both hemispheres, 1979 to 2026. '
         f'The Arctic declines steadily throughout. The Antarctic is flat until 2015 then falls sharply.">']
    import math
    for g in range(int(math.ceil(lo)), int(math.floor(hi)) + 1):
        p.append(f'<line x1="{L}" y1="{yy(g):.1f}" x2="{W-R}" y2="{yy(g):.1f}" stroke="{GRID}" stroke-width="1"/>')
        p.append(f'<text x="{L-10}" y="{yy(g)+4:.1f}" fill="{FAINT}" font-family="{MONO}" '
                 f'font-size="11" text-anchor="end">{g}</text>')
    for tick in (1980, 1990, 2000, 2010, 2020):
        p.append(f'<text x="{x(tick):.1f}" y="{H-22}" fill="{FAINT}" font-family="{MONO}" '
                 f'font-size="11" text-anchor="middle">{tick}</text>')

    # the break: Antarctic peak 2014 to trough 2023
    p.append(f'<rect x="{x(2014):.1f}" y="{T}" width="{x(2023)-x(2014):.1f}" height="{H-T-B}" '
             f'fill="{ANTARCTIC}" opacity="0.07"/>')
    p.append(f'<text x="{(x(2014)+x(2023))/2:.1f}" y="{T+16}" fill="{FAINT}" font-family="{FONT}" '
             f'font-size="11" text-anchor="middle">2014 peak to 2023 trough</text>')

    for data, col, name in ((ar, ARCTIC, "Arctic"), (an, ANTARCTIC, "Antarctic")):
        seg, pen_up = [], True
        for y, v in data:
            if v is None:
                pen_up = True
                continue
            seg.append(f"{'M' if pen_up else 'L'}{x(y):.1f},{yy(v):.1f}")
            pen_up = False
        p.append(f'<path d="{" ".join(seg)}" fill="none" stroke="{col}" stroke-width="2" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
        ly, lv = [(y, v) for y, v in data if v is not None][-1]
        p.append(f'<circle cx="{x(ly):.1f}" cy="{yy(lv):.1f}" r="4" fill="{col}" '
                 f'stroke="#061420" stroke-width="2"/>')
        p.append(f'<text x="{x(ly)+12:.1f}" y="{yy(lv)+4:.1f}" fill="{col}" font-family="{FONT}" '
                 f'font-size="13" font-weight="500">{name}</text>')

    p.append(f'<text x="{L}" y="{H-6}" fill="{FAINT}" font-family="{FONT}" font-size="11">'
             f'Annual mean of twelve monthly means, million km². 1987 omitted: the satellite '
             f'transition leaves it too sparse to average. NSIDC Sea Ice Index v4.</text>')
    p.append("</svg>")
    return "\n".join(p)


def fig2(db):
    W, H = 900, 330
    L, R, T, B = 58, 24, 46, 46
    data = both_low(db)
    hi = max(v for _, v in data) * 1.18
    bw = (W - L - R) / len(data) - 3
    x = lambda i: L + i * ((W - L - R) / len(data))
    yy = lambda v: T + (1 - v / hi) * (H - T - B)
    base = yy(0)

    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
         f'role="img" aria-label="Days per year when both poles were more than one million square kilometres '
         f'below normal. Zero every year from 1979 to 2015, then rising sharply after 2016, peaking at 148 days in 2025.">']
    for g in (50, 100, 150):
        p.append(f'<line x1="{L}" y1="{yy(g):.1f}" x2="{W-R}" y2="{yy(g):.1f}" stroke="{GRID}" stroke-width="1"/>')
        p.append(f'<text x="{L-10}" y="{yy(g)+4:.1f}" fill="{FAINT}" font-family="{MONO}" '
                 f'font-size="11" text-anchor="end">{g}</text>')
    p.append(f'<line x1="{L}" y1="{base:.1f}" x2="{W-R}" y2="{base:.1f}" stroke="{GRID}" stroke-width="1"/>')

    for i, (y, v) in enumerate(data):
        if v == 0:
            continue
        h = base - yy(v)
        p.append(f'<rect x="{x(i):.1f}" y="{yy(v):.1f}" width="{bw:.1f}" height="{h:.1f}" '
                 f'rx="4" fill="{ANTARCTIC}"/>')
        if v >= 38:
            p.append(f'<text x="{x(i)+bw/2:.1f}" y="{yy(v)-8:.1f}" fill="{INK}" font-family="{MONO}" '
                     f'font-size="11" text-anchor="middle">{v}</text>')

    for tick in (1980, 1990, 2000, 2010, 2020, 2026):
        i = tick - 1979
        p.append(f'<text x="{x(i)+bw/2:.1f}" y="{H-22}" fill="{FAINT}" font-family="{MONO}" '
                 f'font-size="11" text-anchor="middle">{tick}</text>')

    p.append(f'<text x="{L}" y="{T-18}" fill="{DIM}" font-family="{FONT}" font-size="12">'
             f'Thirty-seven consecutive years at zero, then this.</text>')
    p.append(f'<text x="{L}" y="{H-6}" fill="{FAINT}" font-family="{FONT}" font-size="11">'
             f'Days per year with both poles more than 1.0 million km² below their 1991 to 2020 normal. '
             f'2026 is incomplete, through 12 December.</text>')
    p.append("</svg>")
    return "\n".join(p)


if __name__ == "__main__":
    db = sqlite3.connect(DB)
    os.makedirs(OUT, exist_ok=True)
    for name, svg in (("ice-extent-both-poles.svg", fig1(db)), ("ice-both-poles-low-days.svg", fig2(db))):
        open(os.path.join(OUT, name), "w").write(svg)
        print(f"wrote {name}  ({len(svg):,} bytes)")
