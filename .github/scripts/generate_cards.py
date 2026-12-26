#!/usr/bin/env python3
"""Generate neon cyber SVG cards from live GitHub data (stdlib only)."""
import datetime as dt
import html
import json
import math
import os
import re
import sys
import time
import urllib.request

USER = os.environ.get("PROFILE_USER", "trusts3596-create")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUT_DIR = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "generated")
OUT_DIR = os.path.normpath(OUT_DIR)

UA = "Mozilla/5.0 (compatible; MuzzleCyberProfile/1.0)"


def fetch_bytes(url, is_api=False):
    headers = {"User-Agent": UA}
    if is_api:
        headers["Accept"] = "application/vnd.github+json"
        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read()
        except Exception:
            if attempt == 5:
                raise
            time.sleep(1.5 * (attempt + 1))
    return b""


def fetch_days():
    raw = fetch_bytes(f"https://github.com/users/{USER}/contributions").decode("utf-8", "ignore")
    tips = {}
    for tid, text in re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>', raw, re.S):
        m = re.search(r"(\d+)\s+contribution", text)
        tips[tid] = int(m.group(1)) if m else 0
    cells = []
    for tag in re.findall(r"<td\b[^>]*>", raw):
        if "data-date=" not in tag:
            continue
        d = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        cid = re.search(r'id="([^"]+)"', tag)
        lvl = re.search(r'data-level="(\d+)"', tag)
        if d and cid:
            cells.append((d.group(1), tips.get(cid.group(1), 0), int(lvl.group(1)) if lvl else 0))
    cells.sort(key=lambda x: x[0])
    today = dt.date.today().isoformat()
    cells = [c for c in cells if c[0] <= today]
    return cells


def compute_streaks(dates_counts):
    day_set = {d for d, c in dates_counts if c > 0}
    if not day_set:
        return 0, 0
    all_days = sorted(dt.date.fromisoformat(d) for d in day_set)
    longest = cur = 1
    for i in range(1, len(all_days)):
        if (all_days[i] - all_days[i - 1]).days == 1:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 1
    latest = max(dt.date.fromisoformat(d) for d, _ in dates_counts)
    cursor = latest if latest in all_days else latest - dt.timedelta(days=1)
    active = 0
    while cursor in day_set:
        active += 1
        cursor -= dt.timedelta(days=1)
    return active, longest


def fetch_repo_stats():
    repos = json.loads(fetch_bytes(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner", is_api=True).decode("utf-8"))
    own = [r for r in repos if not r.get("fork")]
    stars = sum(r.get("stargazers_count", 0) for r in own)
    forks = sum(r.get("forks_count", 0) for r in own)
    agg = {}
    for r in own:
        try:
            langs = json.loads(fetch_bytes(r["languages_url"], is_api=True).decode("utf-8"))
            for k, v in langs.items():
                agg[k] = agg.get(k, 0) + int(v)
        except Exception as e:
            print(f"warn languages {r.get('name')}: {e}", file=sys.stderr)
    top_langs = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)[:6]
    total_lang = sum(agg.values()) or 1
    return len(own), stars, forks, top_langs, total_lang


def lerp(a, b, t):
    return a + (b - a) * t


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def shade(rgb, factor, tint=(56, 189, 248), tint_mix=0.0):
    c = tuple(v * factor for v in rgb)
    c = tuple(lerp(c[i], tint[i], tint_mix) for i in range(3))
    return rgb_hex(c)


def interp_stops(stops, t):
    t = max(0.0, min(1.0, t))
    pos = t * (len(stops) - 1)
    i = min(int(pos), len(stops) - 2)
    f = pos - i
    a, b = hex_rgb(stops[i]), hex_rgb(stops[i + 1])
    return tuple(lerp(a[j], b[j], f) for j in range(3))


def build_isometric(cells):
    weeks = [cells[i:i + 7] for i in range(0, len(cells), 7)]
    max_count = max((c[1] for c in cells), default=1) or 1
    n = len(weeks)
    step = (n + 3) // 4
    plates = [weeks[i:i + step] for i in range(0, n, step)][:4]
    while len(plates) < 4:
        plates.append([])
    S = 20.0
    tw = S * math.sqrt(3) / 2
    th = S * 0.5

    def bar_h(count):
        return 2.5 if count == 0 else min(104, 10 + math.sqrt(count) * 14)

    slot_x = [262, 738]
    slot_top = [138, 522]
    placed_groups = []
    plate_sparkles = []
    max_bottom = 0

    for pi, pweeks in enumerate(plates):
        col, row = pi % 2, pi // 2
        scx, stop = slot_x[col], slot_top[row]
        if not pweeks:
            continue

        def proj(gx, gy, h):
            return (gx - gy) * tw, (gx + gy) * th - h

        cubelist = []
        px_all, py_all = [], []
        for gx, wk in enumerate(pweeks):
            for gy, (_, count, level) in enumerate(wk):
                h = bar_h(count)
                cx, top_y = proj(gx, gy, h)
                _, base_y = proj(gx, gy, 0)
                ltop, rtop, btop = (cx - tw, top_y), (cx + tw, top_y), (cx, top_y + th)
                top_poly = [(cx, top_y - th), rtop, btop, ltop]
                left_poly = [ltop, btop, (cx, base_y + th), (cx - tw, base_y)]
                right_poly = [rtop, (cx + tw, base_y), (cx, base_y + th), btop]
                for poly in (top_poly, left_poly, right_poly):
                    for px, py in poly:
                        px_all.append(px)
                        py_all.append(py)

                def fmt(poly):
                    return " ".join(f"{px:.1f},{py:.1f}" for px, py in poly)

                if count == 0:
                    top_c, left_c, right_c = "#1E2A52", "#101736", "#162042"
                else:
                    t = math.log1p(count) / math.log1p(max_count)
                    col = interp_stops(["#38BDF8", "#6366F1", "#A855F7", "#EC4899"], t)
                    top_c = shade(col, 1.18, (255, 255, 255), 0.12)
                    left_c = shade(col, 0.50, (30, 27, 75), 0.2)
                    right_c = shade(col, 0.78, (99, 102, 241), 0.1)
                cubelist.append((gx + gy, f'<polygon points="{fmt(left_poly)}" fill="{left_c}"/><polygon points="{fmt(right_poly)}" fill="{right_c}"/><polygon points="{fmt(top_poly)}" fill="{top_c}"/>'))
        cubelist.sort(key=lambda x: x[0])

        nw = len(pweeks)
        plat_h = 10.0

        def fmt_pts(pts):
            return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)

        pa = proj(-0.8, -0.8, 0)
        pb = proj(nw - 0.2, -0.8, 0)
        pc = proj(nw - 0.2, 6.8, 0)
        pd = proj(-0.8, 6.8, 0)
        shift = lambda pt, dy_: (pt[0], pt[1] + dy_)
        plat_svg = (
            f'<polygon points="{fmt_pts([pd, pc, shift(pc, plat_h), shift(pd, plat_h)])}" fill="#0C1430"/>'
            f'<polygon points="{fmt_pts([pb, pc, shift(pc, plat_h), shift(pb, plat_h)])}" fill="#151E48"/>'
            f'<polygon points="{fmt_pts([pa, pb, pc, pd])}" fill="#131C40" stroke="#38BDF8" stroke-opacity="0.4" stroke-width="1.2"/>'
            f'<polyline points="{fmt_pts([shift(pd, plat_h), shift(pc, plat_h), shift(pb, plat_h)])}" fill="none" stroke="#38BDF8" stroke-opacity="0.45" stroke-width="1.2"/>'
        )
        for x, y in (pa, pb, pc, pd):
            px_all.extend([x - 12, x + 12])
            py_all.extend([y - 12, y + plat_h + 12])

        mlabels = []
        label_gx = sorted(set([0, max(0, nw // 2), max(0, nw - 1)]))
        seen_m = set()
        for gx in label_gx:
            m = int(pweeks[gx][0][0].split("-")[1])
            if m in seen_m:
                continue
            seen_m.add(m)
            lx, ly = proj(gx, 6.8, -plat_h)
            mlabels.append(
                f'<line x1="{lx:.1f}" y1="{ly + 2:.1f}" x2="{lx - 6:.1f}" y2="{ly + 11:.1f}" stroke="#38BDF8" stroke-opacity="0.55"/>'
                f'<text x="{lx - 9:.1f}" y="{ly + 23:.1f}" text-anchor="middle" fill="#93C5FD" font-size="12" font-family="Consolas, monospace" opacity="0.9">{m}月</text>'
            )
            px_all.extend([lx - 30, lx + 10])
            py_all.extend([ly - 4, ly + 28])

        mnx, mxx, mny, mxy = min(px_all), max(px_all), min(py_all), max(py_all)
        dx = scx - (mnx + mxx) / 2
        dy = stop + 34 - mny
        title = f"S{pi + 1} · {pweeks[0][0][0][:7]} ~ {pweeks[-1][-1][0][:7]}"
        col_hex = "#38BDF8" if pi % 2 == 0 else "#C084FC"
        header_txt = f'<text x="{scx}" y="{stop}" text-anchor="middle" fill="{col_hex}" font-size="15" font-weight="700" font-family="Consolas, monospace">{html.escape(title)}</text>'
        body_svg = plat_svg + "".join(s for _, s in cubelist) + "".join(mlabels)
        placed_groups.append(f"{header_txt}<g transform=\"translate({dx:.1f},{dy:.1f})\">{body_svg}</g>")

        for gx, wk in enumerate(pweeks):
            for gy, (_, count, _) in enumerate(wk):
                if count >= max(10, max_count * 0.5):
                    sx_p, sy_p = proj(gx, gy, bar_h(count) + 16)
                    plate_sparkles.append((sx_p + dx, sy_p + dy))
        max_bottom = max(max_bottom, mxy + dy)

    W, H = 1000, int(max_bottom + 64)
    sparkles = []
    for idx, (cx, top_y) in enumerate(plate_sparkles):
        delay = f"{(idx % 11) * 0.31:.2f}s"
        sparkles.append(f'<circle cx="{cx:.1f}" cy="{top_y:.1f}" r="2.6" fill="#FDE047"><animate attributeName="opacity" values="0.15;1;0.15" dur="2.4s" begin="{delay}" repeatCount="indefinite"/></circle>')

    out = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1126"/>
      <stop offset="55%" stop-color="#121036"/>
      <stop offset="100%" stop-color="#1E1038"/>
    </linearGradient>
    <linearGradient id="border" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#38BDF8"/>
      <stop offset="50%" stop-color="#A855F7"/>
      <stop offset="100%" stop-color="#EC4899"/>
    </linearGradient>
    <radialGradient id="floorGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#7C3AED" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#7C3AED" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect x="2" y="2" width="{W - 4}" height="{H - 4}" rx="18" fill="url(#bg)" stroke="url(#border)" stroke-width="2.5"/>
  <ellipse cx="500" cy="{int(H * 0.52)}" rx="450" ry="{int(H * 0.42)}" fill="url(#floorGlow)"/>
  <g font-family="Consolas, monospace">
    <text x="28" y="38" fill="#E0F2FE" font-size="18" font-weight="700">ISOMETRIC MATRIX // 立体贡献魔方</text>
    <text x="{W - 28}" y="38" text-anchor="end" fill="#F472B6" font-size="14" font-weight="700">PEAK {max_count}/DAY</text>
    <line x1="28" y1="52" x2="{W - 28}" y2="52" stroke="url(#border)" stroke-width="1.5" opacity="0.6"/>
  </g>
  {''.join(placed_groups)}
  <g>{''.join(sparkles)}</g>
  <g font-family="Consolas, monospace" font-size="12" fill="#94A3B8">
    <rect x="30" y="{H - 31}" width="12" height="12" rx="2" fill="#38BDF8"/>
    <rect x="45" y="{H - 31}" width="12" height="12" rx="2" fill="#6366F1"/>
    <rect x="60" y="{H - 31}" width="12" height="12" rx="2" fill="#A855F7"/>
    <rect x="75" y="{H - 31}" width="12" height="12" rx="2" fill="#EC4899"/>
    <text x="95" y="{H - 21}">LOW -&gt; HIGH</text>
    <text x="{W - 30}" y="{H - 21}" text-anchor="end">live isometric render · GitHub Actions</text>
  </g>
</svg>'''
    return out


def build_stats_card(total_contrib, active_streak, longest_streak, repo_count, stars, peak_day):
    W, H = 560, 300
    tiles = [
        ("CONTRIBUTIONS", f"{total_contrib:,}", "#38BDF8"),
        ("CURR STREAK", f"{active_streak}d", "#34D399"),
        ("BEST STREAK", f"{longest_streak}d", "#FACC15"),
        ("PUBLIC REPOS", f"{repo_count}", "#C084FC"),
        ("STARS EARNED", f"{stars}", "#F472B6"),
        ("PEAK / DAY", f"{peak_day}", "#FB923C"),
    ]
    body = []
    for i, (label, val, col) in enumerate(tiles):
        r, c = divmod(i, 3)
        x = 24 + c * 174
        y = 66 + r * 104
        body.append(f'''<g>
      <rect x="{x}" y="{y}" width="162" height="90" rx="12" fill="#131B3D" stroke="{col}" stroke-opacity="0.35"/>
      <rect x="{x}" y="{y + 86}" width="162" height="4" rx="2" fill="{col}" opacity="0.85">
        <animate attributeName="opacity" values="0.35;1;0.35" dur="{2.4 + i * 0.25:.2f}s" repeatCount="indefinite"/>
      </rect>
      <text x="{x + 81}" y="{y + 28}" text-anchor="middle" fill="#94A3B8" font-size="11" font-family="Consolas, monospace" letter-spacing="1">{html.escape(label)}</text>
      <text x="{x + 81}" y="{y + 64}" text-anchor="middle" fill="{col}" font-size="30" font-weight="700" font-family="Consolas, monospace">{html.escape(val)}</text>
    </g>''')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="sbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1126"/>
      <stop offset="100%" stop-color="#1A123B"/>
    </linearGradient>
    <linearGradient id="sborder" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#38BDF8"/>
      <stop offset="100%" stop-color="#EC4899"/>
    </linearGradient>
  </defs>
  <rect x="1.5" y="1.5" width="{W - 3}" height="{H - 3}" rx="16" fill="url(#sbg)" stroke="url(#sborder)" stroke-width="2.5"/>
  <text x="24" y="36" fill="#E0F2FE" font-size="16" font-weight="700" font-family="Consolas, monospace">PLAYER STATS // 鱼塘战力</text>
  <circle cx="{W - 44}" cy="31" r="4" fill="#34D399">
    <animate attributeName="opacity" values="1;0.2;1" dur="1.8s" repeatCount="indefinite"/>
  </circle>
  <text x="{W - 54}" y="35" text-anchor="end" fill="#34D399" font-size="10" font-family="Consolas, monospace">LIVE</text>
  {''.join(body)}
</svg>'''


LANG_COLORS = {
    "Kotlin": "#C084FC", "ArkTS": "#38BDF8", "C#": "#EC4899", "Java": "#FB923C",
    "JavaScript": "#FACC15", "Python": "#34D399", "TypeScript": "#60A5FA", "Shell": "#A3E635",
    "HTML": "#F87171", "CSS": "#818CF8", "C++": "#F472B6", "PowerShell": "#38BDF8",
}


def build_langs_card(top_langs, total_lang):
    W, H = 560, 300
    top_total = sum(v for _, v in top_langs) or 1
    stack = []
    sx = 24
    bar_full = W - 48
    for idx, (name, val) in enumerate(top_langs):
        frac = val / top_lang_total_safe(top_langs)
        w = max(4, round(bar_full * frac, 1))
        col = LANG_COLORS.get(name, "#94A3B8")
        stack.append(f'<rect x="{sx:.1f}" y="62" width="{w}" height="14" fill="{col}"/>')
        sx += w

    rows = []
    for i, (name, val) in enumerate(top_langs):
        col = LANG_COLORS.get(name, "#94A3B8")
        pct = val * 100.0 / total_lang
        y = 98 + i * 31
        bw = max(6, round(280 * val / top_langs[0][1]))
        rows.append(f'''<text x="24" y="{y + 13}" fill="#E2E8F0" font-size="12.5" font-family="Consolas, monospace" font-weight="600">{html.escape(name)}</text>
    <rect x="126" y="{y + 1}" width="290" height="15" rx="7.5" fill="#162040"/>
    <rect x="126" y="{y + 1}" width="{bw}" height="15" rx="7.5" fill="{col}">
      <animate attributeName="width" from="0" to="{bw}" dur="0.9s" begin="{i * 0.14:.2f}s" fill="freeze"/>
    </rect>
    <text x="{W - 24}" y="{y + 13}" text-anchor="end" fill="{col}" font-size="12.5" font-family="Consolas, monospace" font-weight="700">{pct:.1f}%</text>''')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="lbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1126"/>
      <stop offset="100%" stop-color="#1E1038"/>
    </linearGradient>
    <linearGradient id="lborder" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#EC4899"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
  </defs>
  <rect x="1.5" y="1.5" width="{W - 3}" height="{H - 3}" rx="16" fill="url(#lbg)" stroke="url(#lborder)" stroke-width="2.5"/>
  <text x="24" y="36" fill="#FCE7F3" font-size="16" font-weight="700" font-family="Consolas, monospace">LANGUAGE MATRIX // 语言构成</text>
  <clipPath id="stackClip"><rect x="24" y="62" width="{bar_full}" height="14" rx="7"/></clipPath>
  <g clip-path="url(#stackClip)">{''.join(stack)}</g>
  {''.join(rows)}
</svg>'''


def top_lang_total_safe(top_langs):
    return sum(v for _, v in top_langs) or 1


def build_divider():
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="22" viewBox="0 0 1000 22">
  <defs>
    <linearGradient id="dl" gradientUnits="userSpaceOnUse" x1="20" y1="11" x2="980" y2="11">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0"/>
      <stop offset="25%" stop-color="#38BDF8"/>
      <stop offset="50%" stop-color="#A855F7"/>
      <stop offset="75%" stop-color="#EC4899"/>
      <stop offset="100%" stop-color="#EC4899" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <line x1="20" y1="11" x2="980" y2="11" stroke="url(#dl)" stroke-width="2"/>
  <circle cx="60" cy="11" r="4" fill="#FFFFFF">
    <animate attributeName="cx" values="60;940;60" dur="7s" repeatCount="indefinite"/>
    <animate attributeName="fill" values="#38BDF8;#EC4899;#38BDF8" dur="7s" repeatCount="indefinite"/>
  </circle>
</svg>'''


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    cells = fetch_days()
    if len(cells) < 100:
        raise RuntimeError(f"unexpected contribution cell count: {len(cells)}")
    dates_counts = [(d, c) for d, c, _ in cells]
    total_contrib = sum(c for _, c in dates_counts)
    peak_day = max(c for _, c in dates_counts)
    active, longest = compute_streaks(dates_counts)
    repo_count, stars, forks, top_langs, total_lang = fetch_repo_stats()
    print(f"contrib={total_contrib} active={active} longest={longest} peak={peak_day} repos={repo_count} stars={stars}")
    print("langs:", top_langs)

    files = {
        "isometric-3d.svg": build_isometric(cells),
        "stats-card.svg": build_stats_card(total_contrib, active, longest, repo_count, stars, peak_day),
        "langs-card.svg": build_langs_card(top_langs, total_lang),
        "neon-divider.svg": build_divider(),
    }
    for name, content in files.items():
        p = os.path.join(OUT_DIR, name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        print("wrote", p, len(content))


if __name__ == "__main__":
    main()
