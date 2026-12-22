"""Generate an isometric 3D GitHub contribution skyline SVG (stdlib only).

Fetches public contribution calendar data from https://github.com/users/<user>/contributions
and writes a dark-mode animated SVG to assets/skyline.svg.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
import urllib.request
from collections import Counter

USERNAME = os.environ.get("GH_USERNAME", "mowkpa")
OUTPUT_PATH = os.environ.get("SKYLINE_OUTPUT", "assets/skyline.svg")

# Palette matched to Moksh's profile theme (Sky -> Emerald -> Amber)
LEVEL_COLORS = {
    0: ("#161b22", "#11161d", "#0e1319"),  # top, left, right
    1: ("#0e4a5f", "#0a3646", "#082936"),
    2: ("#2dd4bf", "#1f9c8d", "#167469"),
    3: ("#38bdf8", "#2388b8", "#186287"),
    4: ("#fbbf24", "#c99416", "#966d0c"),
}

LEVEL_HEIGHTS = {
    0: 2.5,
    1: 16.0,
    2: 30.0,
    3: 46.0,
    4: 64.0,
}

WEEKDAY_NAMES = [
    "Mondays",
    "Tuesdays",
    "Wednesdays",
    "Thursdays",
    "Fridays",
    "Saturdays",
    "Sundays",
]


def fetch_contributions(username: str) -> tuple[list[tuple[dt.date, int, int]], int]:
    # Prefer GitHub GraphQL API when running inside GitHub Actions (reliable & includes exact daily counts)
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            import json

            query = """
            query($login: String!) {
              user(login: $login) {
                contributionsCollection {
                  contributionCalendar {
                    totalContributions
                    weeks {
                      contributionDays {
                        date
                        contributionCount
                        contributionLevel
                      }
                    }
                  }
                }
              }
            }
            """
            payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
            gql_req = urllib.request.Request(
                "https://api.github.com/graphql",
                data=payload,
                headers={
                    "Authorization": f"bearer {token}",
                    "Content-Type": "application/json",
                    "User-Agent": "mowkpa-skyline-generator/1.0",
                },
            )
            with urllib.request.urlopen(gql_req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            level_map = {
                "NONE": 0,
                "FIRST_QUARTILE": 1,
                "SECOND_QUARTILE": 2,
                "THIRD_QUARTILE": 3,
                "FOURTH_QUARTILE": 4,
            }
            days_gql: list[tuple[dt.date, int, int]] = []
            for week in cal["weeks"]:
                for item in week["contributionDays"]:
                    d = dt.date.fromisoformat(item["date"])
                    cnt = int(item["contributionCount"])
                    lvl = level_map.get(item["contributionLevel"], 0)
                    days_gql.append((d, lvl, cnt))
            if days_gql:
                days_gql.sort(key=lambda x: x[0])
                return days_gql, int(cal["totalContributions"])
        except Exception as exc:
            print(f"GraphQL fallback skipped: {exc}", file=sys.stderr)

    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; mowkpa-skyline-generator/1.0)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    total_match = re.search(
        r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year",
        html,
        re.IGNORECASE,
    )
    total_count = int(total_match.group(1).replace(",", "")) if total_match else 0

    id_to_count: dict[str, int] = {}
    for tooltip_m in re.finditer(
        r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>',
        html,
        re.DOTALL,
    ):
        cid, text = tooltip_m.group(1), tooltip_m.group(2)
        num_m = re.search(r"(\d+)\s+contribution", text)
        id_to_count[cid] = int(num_m.group(1)) if num_m else 0

    entries: dict[dt.date, tuple[int, int]] = {}
    # Match each <td ...> tag independently so attribute order/newlines never break parsing
    for tag_m in re.finditer(r"<td\b[^>]*>", html, re.DOTALL | re.IGNORECASE):
        tag = tag_m.group(0)
        dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        lm = re.search(r'data-level="([0-4])"', tag)
        if not dm or not lm:
            continue
        im = re.search(r'id="([^"]+)"', tag)
        d = dt.date.fromisoformat(dm.group(1))
        lvl = int(lm.group(1))
        cnt = id_to_count.get(im.group(1), lvl) if im else lvl
        entries[d] = (lvl, cnt)

    if not entries:
        raise RuntimeError(f"Could not parse contribution cells from GitHub HTML (len={len(html)})")

    days = sorted((d, lv, cn) for d, (lv, cn) in entries.items())
    if total_count == 0:
        total_count = sum(cn for _, _, cn in days)
    return days, total_count


def iso_bar(cx: float, cy: float, w: float, d: float, h: float, colors: tuple[str, str, str]) -> str:
    top_c, left_c, right_c = colors
    # Isometric diamond footprint
    hw = w / 2.0
    hd = d / 2.0
    # Base corners around (cx, cy)
    p_n = (cx, cy - hd)
    p_e = (cx + hw, cy)
    p_s = (cx, cy + hd)
    p_w = (cx - hw, cy)
    # Top corners lifted by h
    t_n = (p_n[0], p_n[1] - h)
    t_e = (p_e[0], p_e[1] - h)
    t_s = (p_s[0], p_s[1] - h)
    t_w = (p_w[0], p_w[1] - h)

    def pts(*coords: tuple[float, float]) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)

    return (
        f'<polygon points="{pts(t_w, t_s, p_s, p_w)}" fill="{left_c}"/>'
        f'<polygon points="{pts(t_s, t_e, p_e, p_s)}" fill="{right_c}"/>'
        f'<polygon points="{pts(t_n, t_e, t_s, t_w)}" fill="{top_c}"/>'
    )


def render_svg(days: list[tuple[dt.date, int, int]], total_count: int) -> str:
    # Keep last 52 weeks (up to 364..371 days)
    start_date = days[0][0]
    # Align Sunday = 0 (GitHub columns)
    grid_days: dict[tuple[int, int], tuple[dt.date, int, int]] = {}
    max_week = 0
    for d, lvl, cnt in days:
        delta = (d - start_date).days
        # offset by start weekday (Sun=0)
        start_sun_offset = (start_date.weekday() + 1) % 7
        col = (delta + start_sun_offset) // 7
        row = (d.weekday() + 1) % 7
        if col > max_week:
            max_week = col
        grid_days[(col, row)] = (d, lvl, cnt)

    # Stats
    busiest = max(days, key=lambda x: (x[2], x[1], x[0]))
    busiest_label = busiest[0].strftime("%b %-d") if os.name != "nt" else busiest[0].strftime("%b %d").replace(" 0", " ")
    busiest_sub = f"{busiest[2]} contributions" if busiest[2] > 0 else "Peak sprint"

    weekday_totals: Counter[int] = Counter()
    for d, lvl, cnt in days:
        weekday_totals[d.weekday()] += max(cnt, 0) if cnt > 0 else lvl
    top_wd = weekday_totals.most_common(1)[0][0] if weekday_totals else 0
    active_day_label = WEEKDAY_NAMES[top_wd]

    ox, oy = 114.0, 94.0
    dx_w, dy_w = 8.9, 1.95
    dx_d, dy_d = -6.8, 4.15

    # Painter's algorithm: back-to-front (week ascending, day ascending)
    bars_svg: list[str] = []
    peak_xy: tuple[float, float, float] | None = None
    month_labels: list[str] = []
    seen_months: set[tuple[int, int]] = set()

    for w in range(max_week + 1):
        for r in range(7):
            cx = ox + w * dx_w + r * dx_d
            cy = oy + w * dy_w + r * dy_d
            cell = grid_days.get((w, r))
            if cell is None:
                continue
            d, lvl, cnt = cell
            colors = LEVEL_COLORS.get(lvl, LEVEL_COLORS[0])
            h = LEVEL_HEIGHTS.get(lvl, 2.5)
            if lvl > 0 and cnt > 0:
                h = min(68.0, 12.0 + (cnt ** 0.72) * 11.0)
            bars_svg.append(iso_bar(cx, cy, 8.2, 4.6, h, colors))
            if d == busiest[0] and busiest[1] > 0:
                peak_xy = (cx, cy, h)

            if r == 6 and (d.year, d.month) not in seen_months and d.day <= 7:
                seen_months.add((d.year, d.month))
                m_lbl = d.strftime("%b")
                month_labels.append(
                    f'<text x="{cx - 4:.1f}" y="{cy + 16:.1f}" class="mono" font-size="9.5" fill="#6e7681">{m_lbl}</text>'
                )

    callout_svg = ""
    if peak_xy is not None:
        px, py, ph = peak_xy
        top_y = py - ph - 22
        callout_svg = (
            f'<g class="floatTip">'
            f'<line x1="{px:.1f}" y1="{py - ph - 3:.1f}" x2="{px:.1f}" y2="{top_y + 1:.1f}" stroke="#fbbf24" stroke-width="1" stroke-dasharray="2 2"/>'
            f'<circle cx="{px:.1f}" cy="{py - ph - 2:.1f}" r="2.6" fill="#fbbf24"/>'
            f'<text x="{px:.1f}" y="{top_y - 4:.1f}" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="#fbbf24">{busiest_label}</text>'
            f'</g>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="880" height="258" viewBox="0 0 880 258" role="img" aria-label="3D Contribution Skyline for @{USERNAME}">
  <defs>
    <linearGradient id="skyBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0d1117"/>
      <stop offset="100%" stop-color="#0f1520"/>
    </linearGradient>
    <clipPath id="skyClip">
      <rect x="0.5" y="0.5" width="879" height="257" rx="12"/>
    </clipPath>
  </defs>
  <style>
    .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif; }}
    @keyframes tipFloat {{ 0%, 100% {{ transform: translateY(0px); }} 50% {{ transform: translateY(-3px); }} }}
    .floatTip {{ animation: tipFloat 3s ease-in-out infinite; }}
  </style>
  <g clip-path="url(#skyClip)">
    <rect x="0" y="0" width="880" height="258" fill="url(#skyBg)"/>
    <text x="28" y="34" class="sans" font-size="16" font-weight="700" fill="#f0f6fc">contribution skyline</text>
    <text x="28" y="51" class="mono" font-size="10.5" fill="#6e7681">last 12 months · rebuilt daily by GitHub Actions</text>

    <!-- Isometric Bars -->
    <g>
      {"".join(bars_svg)}
    </g>

    <!-- Month Labels -->
    <g>
      {"".join(month_labels)}
    </g>

    <!-- Peak Callout -->
    {callout_svg}

    <!-- Legend -->
    <g transform="translate(28, 232)" class="mono" font-size="10" fill="#6e7681">
      <text x="0" y="9">less</text>
      <rect x="30" y="1" width="9" height="9" rx="2" fill="#161b22" stroke="#262c36"/>
      <rect x="42" y="1" width="9" height="9" rx="2" fill="#0e4a5f"/>
      <rect x="54" y="1" width="9" height="9" rx="2" fill="#2dd4bf"/>
      <rect x="66" y="1" width="9" height="9" rx="2" fill="#38bdf8"/>
      <rect x="78" y="1" width="9" height="9" rx="2" fill="#fbbf24"/>
      <text x="93" y="9">more</text>
    </g>

    <!-- Right Stats Panel -->
    <line x1="654" y1="24" x2="654" y2="234" stroke="#21262d" stroke-width="1"/>
    <g transform="translate(684, 54)">
      <text x="0" y="0" class="mono" font-size="11" fill="#8b949e">contributions</text>
      <text x="0" y="34" class="sans" font-size="36" font-weight="800" fill="#f0f6fc">{total_count}</text>
      <text x="0" y="51" class="mono" font-size="10" fill="#6e7681">in the last 12 months</text>

      <text x="0" y="88" class="mono" font-size="11" fill="#8b949e">busiest day</text>
      <text x="0" y="114" class="sans" font-size="23" font-weight="800" fill="#fbbf24">{busiest_label}</text>
      <text x="0" y="130" class="mono" font-size="10" fill="#6e7681">{busiest_sub}</text>

      <text x="0" y="162" class="mono" font-size="11" fill="#8b949e">most active on</text>
      <text x="0" y="186" class="sans" font-size="21" font-weight="800" fill="#38bdf8">{active_day_label}</text>
    </g>
  </g>
  <rect x="0.5" y="0.5" width="879" height="257" rx="12" fill="none" stroke="#30363d" stroke-width="1"/>
</svg>
'''


def main() -> int:
    days, total = fetch_contributions(USERNAME)
    svg = render_svg(days, total)
    os.makedirs(os.path.dirname(OUTPUT_PATH) or ".", exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {OUTPUT_PATH} for @{USERNAME} ({total} contributions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
