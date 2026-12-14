"""Render animated (and STATIC=1) SVG profile cards at 1000px scale from real data."""

from __future__ import annotations

import base64
import html
import io
import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
from fontTools.subset import Options, Subsetter, load_font, save_font
from fontTools.ttLib import TTFont
from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parent.parent
CARDS_DIR = ROOT / "cards"
DATA_PATH = ROOT / "data" / "contributions.json"
CUTOUT_PATH = ROOT / "assets" / "portrait_cutout.png"
PHOTO_PATH = ROOT / "assets" / "photo.jpg"
FONTS_DIR = ROOT / "assets" / "fonts"

STATIC = os.environ.get("STATIC", "0") == "1"

# Palette: Warm Paper + Deep Emerald brand accent
BG_CARD = "#FAF8F4"
BORDER = "#E5E0D5"
INK = "#18181B"
MUTED = "#71717A"
BODY = "#3F3F46"
BRAND = "#0F766E"
# Zero days use palest brand tint (#E6F4F1), active days use 4 progressively darker emerald quartiles
HEAT_COLORS = ["#E6F4F1", "#99F6E4", "#2DD4BF", "#14B8A6", "#0F766E"]

SUBSET_CHARS = "".join(chr(c) for c in range(32, 127)) + "→←↑↓↗•·—★"


def verify_font_subfamily(ttf_path: Path, expected_subfamily: str) -> None:
    """Verify the OpenType name table so Regular and Italic fonts are never swapped."""
    tt = TTFont(str(ttf_path))
    subfamily = ""
    for record in tt["name"].names:
        if record.nameID == 2:
            subfamily = record.toUnicode().strip()
            break
    if expected_subfamily.lower() not in subfamily.lower():
        raise ValueError(
            f"Font {ttf_path.name} expected subfamily '{expected_subfamily}', found '{subfamily}'"
        )


@lru_cache(maxsize=4)
def subset_woff_b64(filename: str, expected_subfamily: str) -> str:
    ttf_path = FONTS_DIR / filename
    verify_font_subfamily(ttf_path, expected_subfamily)
    opts = Options(flavor="woff")
    font = load_font(str(ttf_path), opts)
    subsetter = Subsetter(opts)
    subsetter.populate(text=SUBSET_CHARS)
    subsetter.subset(font)
    buf = io.BytesIO()
    save_font(font, buf, opts)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def font_faces_css() -> str:
    serif_reg = subset_woff_b64("InstrumentSerif-Regular.ttf", "Regular")
    serif_it = subset_woff_b64("InstrumentSerif-Italic.ttf", "Italic")
    mono_reg = subset_woff_b64("JetBrainsMono-Regular.ttf", "Regular")
    return f"""
      @font-face {{
        font-family: 'Instrument Serif';
        font-style: normal;
        font-weight: 400;
        src: url('data:font/woff;base64,{serif_reg}') format('woff');
      }}
      @font-face {{
        font-family: 'Instrument Serif';
        font-style: italic;
        font-weight: 400;
        src: url('data:font/woff;base64,{serif_it}') format('woff');
      }}
      @font-face {{
        font-family: 'JetBrains Mono';
        font-style: normal;
        font-weight: 400;
        src: url('data:font/woff;base64,{mono_reg}') format('woff');
      }}
    """


def base_styles(extra: str = "") -> str:
    anim = (
        """
      .fade-up { opacity: 1; }
      .fade-in { opacity: 1; }
      .bar-grow { transform: scaleY(1); }
      .anim-row { opacity: 1; }
    """
        if STATIC
        else """
      .fade-up { opacity: 0; animation: fadeUp 0.55s ease-out forwards; }
      .fade-in { opacity: 0; animation: fadeIn 0.45s ease-out forwards; }
      .bar-grow { transform-box: fill-box; transform-origin: bottom; transform: scaleY(0); animation: barGrow 0.6s cubic-bezier(0.22, 1, 0.36, 1) forwards; }
      .anim-row { opacity: 0; animation: rowPrint 0.14s steps(1, end) forwards; }
      @keyframes fadeUp {
        from { opacity: 0; transform: translateY(8px); }
        to { opacity: 1; transform: translateY(0); }
      }
      @keyframes fadeIn { to { opacity: 1; } }
      @keyframes barGrow { to { transform: scaleY(1); } }
      @keyframes rowPrint { to { opacity: 1; } }
      @media (prefers-reduced-motion: reduce) {
        .fade-up, .fade-in, .bar-grow, .anim-row {
          animation: none !important;
          opacity: 1 !important;
          transform: none !important;
        }
      }
    """
    )
    return f"""
      {font_faces_css()}
      .card {{ fill: {BG_CARD}; stroke: {BORDER}; stroke-width: 1.5; }}
      .serif {{ font-family: 'Instrument Serif', Georgia, serif; fill: {INK}; }}
      .serif-it {{ font-family: 'Instrument Serif', Georgia, serif; font-style: italic; }}
      .mono {{ font-family: 'JetBrains Mono', monospace; }}
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }}
      {anim}
      {extra}
    """


def delay_attr(ms: int) -> str:
    return "" if STATIC else f' style="animation-delay:{ms}ms"'


def build_ascii_rows(rows: int = 90, char_aspect: float = 0.80) -> tuple[list[str], int]:
    """Convert background-removed Option A portrait into monochrome ASCII lines."""
    src_path = CUTOUT_PATH if CUTOUT_PATH.exists() else PHOTO_PATH
    im = Image.open(src_path).convert("RGB")
    raw = np.array(im.convert("L"), dtype=np.float32)
    bg_mask = raw >= 247

    gray = Image.fromarray(raw.astype(np.uint8))
    gray = ImageEnhance.Contrast(gray).enhance(1.65)
    gray = ImageEnhance.Sharpness(gray).enhance(1.5)
    g = np.array(gray, dtype=np.float32) / 255.0
    g = np.power(g, 1.18) * 255.0
    g[bg_mask] = 255.0

    cols = int(rows * (im.width / im.height) / char_aspect)
    small = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8)).resize(
        (cols, rows), Image.Resampling.LANCZOS
    )
    sg = np.array(small)
    # Avoid '=' and '-' which create horizontal scanline banding across dark blazers
    ramp = "@%#WM8B0Qo*+;:,. "
    lines = []
    for r in range(rows):
        row_chars = []
        for c in range(cols):
            val = sg[r, c]
            if val >= 245:
                row_chars.append(" ")
            else:
                idx = min(len(ramp) - 2, int((val / 245.0) * (len(ramp) - 1)))
                row_chars.append(ramp[idx])
        lines.append("".join(row_chars).rstrip())
    return lines, cols


def render_hero() -> str:
    w, h = 1000, 480
    # Integer 5.00px vertical pitch slightly tighter than glyph cap height prevents subpixel seams at all DPIs
    row_dy = 5.00
    ascii_font = 7.00
    char_aspect = (0.60 * ascii_font) / row_dy
    ascii_lines, cols = build_ascii_rows(rows=85, char_aspect=char_aspect)

    area_x, area_w = 565, 390
    approx_w = cols * ascii_font * 0.60
    if approx_w > area_w:
        scale = area_w / approx_w
        ascii_font *= scale
        row_dy *= scale
        approx_w = cols * ascii_font * 0.60
    ascii_x = area_x + max(0.0, (area_w - approx_w) / 2.0)
    ascii_y0 = max(24.0, (h - len(ascii_lines) * row_dy) / 2.0 + 4.0)

    row_els = []
    for idx, line in enumerate(ascii_lines):
        esc = html.escape(line) if line else " "
        y = ascii_y0 + idx * row_dy
        cls = "ascii-row" if STATIC else "ascii-row anim-row"
        row_els.append(
            f'<text x="{ascii_x:.1f}" y="{y:.2f}" class="{cls}"{delay_attr(idx * 18)}>'
            f'<tspan>{esc}</tspan></text>'
        )

    extra_css = f"""
      .ascii-row {{ font-family: 'JetBrains Mono', monospace; font-size: {ascii_font:.2f}px; fill: {INK}; text-rendering: geometricPrecision; xml:space: preserve; white-space: pre; }}
    """
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Gaurav Gautam Hero Card">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" class="card" />

  <g class="fade-up"{delay_attr(40)}>
    <rect x="48" y="54" width="10" height="10" rx="2.5" fill="{BRAND}" />
    <text x="68" y="64" class="mono" font-size="13.5" letter-spacing="1.6" fill="{MUTED}">B.TECH CSE  ·  FULL-STACK &amp; AI SYSTEMS</text>
  </g>

  <g class="fade-up"{delay_attr(140)}>
    <text x="48" y="182" class="serif" font-size="118" letter-spacing="-1.5">Gaurav</text>
    <text x="48" y="294" class="serif-it" font-size="118" letter-spacing="-1.5" fill="{BRAND}">Gautam</text>
  </g>

  <g class="fade-up"{delay_attr(260)}>
    <text x="50" y="350" class="sans" font-size="19" fill="{BODY}">Building multi-agent MERN backends,</text>
    <text x="50" y="378" class="sans" font-size="19" fill="{BODY}">ML pipelines, and Docker-hosted tools.</text>
  </g>

  <g class="fade-up"{delay_attr(360)}>
    <text x="50" y="432" class="mono" font-size="13.5" fill="{BRAND}">sutradhar.duckdns.org ↗   ·   github.com/gulmohargautam2005-bit</text>
  </g>

  <g>{"".join(row_els)}</g>
</svg>
"""


def compute_quartiles(days: list[dict]) -> tuple[float, float, float]:
    nonzero = sorted(d["count"] for d in days if d["count"] > 0)
    if not nonzero:
        return (1.0, 2.0, 3.0)
    q1, q2, q3 = np.quantile(nonzero, [0.25, 0.50, 0.75])
    return float(q1), float(q2), float(q3)


def count_to_level(count: int, q1: float, q2: float, q3: float) -> int:
    if count <= 0:
        return 0
    if count <= q1:
        return 1
    if count <= q2:
        return 2
    if count <= q3:
        return 3
    return 4


def render_graph(data: dict) -> str:
    w, h = 1000, 300
    days = data["days"]
    first_dt = datetime.strptime(days[0]["date"], "%Y-%m-%d")
    lead_pad = (first_dt.weekday() + 1) % 7

    q1, q2, q3 = compute_quartiles(days)

    cell = 14.0
    gap = 3.0
    step = cell + gap
    origin_x = 51.0
    origin_y = 106.0

    cells_svg = []
    month_labels = []
    seen_months = set()

    for i, d in enumerate(days):
        idx = lead_pad + i
        col = idx // 7
        row = idx % 7
        x = origin_x + col * step
        y = origin_y + row * step
        lvl = count_to_level(int(d["count"]), q1, q2, q3)
        color = HEAT_COLORS[lvl]
        delay = 700 + col * 14
        cls_attr = "" if STATIC else ' class="fade-in"'
        cells_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.0f}" height="{cell:.0f}" rx="3.2" fill="{color}"{cls_attr}{delay_attr(delay)}>'
            f'<title>{d["date"]}: {d["count"]} contributions</title></rect>'
        )

        ym = d["date"][:7]
        if row == 0 and ym not in seen_months:
            seen_months.add(ym)
            lbl = datetime.strptime(ym, "%Y-%m").strftime("%b")
            if 51 <= x <= w - 80:
                month_labels.append(
                    f'<text x="{x:.1f}" y="{origin_y + 7 * step + 18:.1f}" class="mono" font-size="13" fill="{MUTED}">{lbl}</text>'
                )

    legend_items = []
    lx = w - 208
    for idx_l, col_hex in enumerate(HEAT_COLORS):
        legend_items.append(
            f'<rect x="{lx + idx_l * 19}" y="256" width="14" height="14" rx="3" fill="{col_hex}" />'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub contribution heatmap">
  <defs><style>{base_styles()}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" class="card" />

  <g class="fade-up"{delay_attr(650)}>
    <text x="50" y="68" font-size="40" class="serif">Every day, <tspan class="serif-it" fill="{BRAND}">in emerald</tspan></text>
    <text x="{w - 50}" y="62" text-anchor="end" class="mono" font-size="13" letter-spacing="1.4" fill="{MUTED}">REFRESHED DAILY  ·  {data["updated_at"][:10]}</text>
  </g>

  <g>
    {"".join(cells_svg)}
    {"".join(month_labels)}
  </g>

  <g class="fade-up"{delay_attr(1100)}>
    <text x="51" y="268" class="mono" font-size="13" fill="{MUTED}">{data["active_days"]} active days  ·  {data["total_contributions"]} total</text>
    <text x="{lx - 12}" y="268" text-anchor="end" class="mono" font-size="13" fill="{MUTED}">less</text>
    {"".join(legend_items)}
    <text x="{lx + 102}" y="268" class="mono" font-size="13" fill="{MUTED}">more</text>
  </g>
</svg>
"""


def render_bars(data: dict) -> str:
    w, h = 1000, 400
    monthly = data["monthly"][-12:]
    max_val = max([m["count"] for m in monthly] + [1])

    chart_x = 50.0
    baseline_y = 334.0
    max_bar_h = 162.0
    bar_w = 37.0
    gap = 15.0

    best_idx = max(range(len(monthly)), key=lambda i: monthly[i]["count"])
    bars_svg = []
    labels_svg = []

    for i, m in enumerate(monthly):
        cnt = int(m["count"])
        x = chart_x + i * (bar_w + gap)
        cx = x + bar_w / 2.0

        is_best = i == best_idx and cnt > 0
        is_current = i == len(monthly) - 1

        if cnt == 0:
            bh = 4.0
            by = baseline_y - bh
            fill = "#E4E4E7"
        else:
            bh = max(12.0, (cnt / max_val) * max_bar_h)
            by = baseline_y - bh
            fill = BRAND if is_best else ("#D4D4D8" if is_current else INK)

        delay = 1150 + i * 45
        cls_attr = "" if STATIC else ' class="bar-grow"'
        bars_svg.append(
            f'<rect x="{x:.1f}" y="{by:.1f}" width="{bar_w:.0f}" height="{bh:.1f}" rx="5" fill="{fill}"{cls_attr}{delay_attr(delay)} />'
        )
        if is_best:
            cls_lbl = "mono" if STATIC else "mono fade-in"
            bars_svg.append(
                f'<text x="{cx:.1f}" y="{by - 10:.1f}" text-anchor="middle" class="{cls_lbl}" font-size="13.5" fill="{BRAND}"{delay_attr(delay + 180)}>{cnt}</text>'
            )

        lbl_fill = BRAND if is_best else MUTED
        labels_svg.append(
            f'<text x="{cx:.1f}" y="{baseline_y + 26:.1f}" text-anchor="middle" class="mono" font-size="13" fill="{lbl_fill}">{m["label"]}</text>'
        )

    busiest_dt = datetime.strptime(data["busiest_day"]["date"], "%Y-%m-%d").strftime("%b %d")
    total_days = len(data["days"])

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Monthly contributions and streak stats">
  <defs><style>{base_styles()}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" class="card" />

  <g class="fade-up"{delay_attr(1100)}>
    <text x="50" y="54" class="mono" font-size="13" letter-spacing="1.6" fill="{MUTED}">THE LAST 12 MONTHS ON GITHUB</text>
    <text x="50" y="128" font-size="78" class="serif">{data["total_contributions"]} <tspan class="serif-it" fill="{INK}">contributions</tspan></text>
  </g>

  <g>
    {"".join(bars_svg)}
    {"".join(labels_svg)}
  </g>

  <g class="fade-up"{delay_attr(1400)}>
    <text x="712" y="132" font-size="54" class="serif-it" fill="{INK}">{data["current_streak"]}d <tspan font-size="30" fill="{MUTED}">/ {data["longest_streak"]}d</tspan></text>
    <text x="712" y="158" class="sans" font-size="14" fill="{MUTED}">current streak · {data["longest_streak"]}d longest</text>

    <text x="712" y="232" font-size="54" class="serif-it" fill="{INK}">{data["active_days"]} <tspan font-size="30" fill="{MUTED}">/ {total_days}</tspan></text>
    <text x="712" y="258" class="sans" font-size="14" fill="{MUTED}">days with a commit</text>

    <text x="712" y="332" font-size="54" class="serif-it" fill="{INK}">{data["busiest_day"]["count"]}</text>
    <text x="712" y="358" class="sans" font-size="14" fill="{MUTED}">on the busiest day ({busiest_dt})</text>
  </g>
</svg>
"""


def render_tile(
    label: str,
    stat_num: str,
    stat_word: str,
    line1: str,
    line2: str,
    bg_hex: str,
    border_hex: str,
    ink_hex: str,
    sub_hex: str,
    delay: int,
) -> str:
    w, h = 320, 240
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(label)}">
  <defs><style>{base_styles()}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="{bg_hex}" stroke="{border_hex}" stroke-width="1.5" />

  <g class="fade-up"{delay_attr(delay)}>
    <text x="26" y="42" class="mono" font-size="13" letter-spacing="1.6" fill="{sub_hex}">{html.escape(label)}</text>
    <text x="{w - 26}" y="42" text-anchor="end" class="mono" font-size="17" fill="{ink_hex}">→</text>

    <text x="26" y="118" font-size="50" class="serif" fill="{ink_hex}" style="fill:{ink_hex}">{html.escape(stat_num)} <tspan class="serif-it" style="fill:{ink_hex}">{html.escape(stat_word)}</tspan></text>

    <text x="26" y="168" class="sans" font-size="15" fill="{sub_hex}" style="fill:{sub_hex}">{html.escape(line1)}</text>
    <text x="26" y="191" class="sans" font-size="15" fill="{sub_hex}" style="fill:{sub_hex}">{html.escape(line2)}</text>
  </g>
</svg>
"""


def render_coding_header(theme: str) -> str:
    w, h = 1000, 52
    ink = "#F0F6FC" if theme == "dark" else INK
    accent = "#2DD4BF" if theme == "dark" else BRAND
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="What I'm coding">
  <defs><style>{base_styles()}</style></defs>
  <g class="fade-up"{delay_attr(1950)}>
    <text x="4" y="38" font-size="34" class="serif" style="fill:{ink}">What I'm <tspan class="serif-it" style="fill:{accent}">coding</tspan></text>
  </g>
</svg>
"""


def render_repo_card(
    name: str,
    dot_color: str,
    line1: str,
    line2: str,
    line3: str,
    footer: str,
    delay: int,
) -> str:
    w, h = 320, 200
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(name)}">
  <defs><style>{base_styles()}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" class="card" />

  <g class="fade-up"{delay_attr(delay)}>
    <circle cx="30" cy="40" r="5.5" fill="{dot_color}" />
    <text x="44" y="46" class="sans" font-size="19" font-weight="700" fill="{INK}">{html.escape(name)}</text>

    <text x="24" y="86" class="sans" font-size="14.5" fill="{BODY}">{html.escape(line1)}</text>
    <text x="24" y="107" class="sans" font-size="14.5" fill="{BODY}">{html.escape(line2)}</text>
    <text x="24" y="128" class="sans" font-size="14.5" fill="{BODY}">{html.escape(line3)}</text>

    <text x="24" y="172" class="mono" font-size="13" fill="{MUTED}">{html.escape(footer)}</text>
  </g>
</svg>
"""


def render_stack() -> str:
    w, h = 1000, 148
    items = [
        ("Languages", ["Python", "JavaScript", "C++", "SQL / T-SQL"]),
        ("Backend & AI", ["Node / Express", "FastAPI", "LangGraph", "Qdrant RAG", "TensorFlow", "Redis"]),
        ("Frontend & Infra", ["React", "Tailwind", "Socket.IO", "MongoDB", "Docker", "Caddy"]),
    ]

    pills = []
    y_rows = [58, 98]
    # Flatten nicely across 2 spacious rows of pills
    all_pills = [
        ("Python", True),
        ("JavaScript", True),
        ("C++", False),
        ("T-SQL", False),
        ("React", False),
        ("Node / Express", True),
        ("FastAPI", False),
        ("LangGraph", True),
        ("Qdrant", False),
        ("TensorFlow", False),
        ("Redis", False),
        ("MongoDB", False),
        ("Socket.IO", False),
        ("Docker", True),
        ("Caddy", False),
        ("Power BI", False),
    ]

    x, row = 48, 0
    for label, accent in all_pills:
        pw = len(label) * 8.4 + 26
        if x + pw > w - 44:
            row += 1
            x = 48
        y = y_rows[min(row, 1)]
        cls_bg = BRAND if accent else "#FFFFFF"
        stroke = BRAND if accent else "#D6D1C4"
        cls_txt = BG_CARD if accent else INK
        pills.append(
            f'<g class="fade-in"{delay_attr(2750 + row * 120)}>'
            f'<rect x="{x}" y="{y}" width="{pw:.0f}" height="30" rx="8" fill="{cls_bg}" stroke="{stroke}" stroke-width="1" />'
            f'<text x="{x + pw / 2:.1f}" y="{y + 19.5}" text-anchor="middle" class="mono" font-size="13" fill="{cls_txt}">{html.escape(label)}</text>'
            f"</g>"
        )
        x += pw + 10

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Tech stack">
  <defs><style>{base_styles()}</style></defs>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" class="card" />
  <g class="fade-up"{delay_attr(2700)}>
    <text x="48" y="38" class="mono" font-size="13" letter-spacing="1.6" fill="{MUTED}">TECH STACK  ·  TOOLS I BUILD WITH</text>
  </g>
  {"".join(pills)}
</svg>
"""


def main() -> None:
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))

    (CARDS_DIR / "hero.svg").write_text(render_hero(), encoding="utf-8")
    (CARDS_DIR / "graph.svg").write_text(render_graph(data), encoding="utf-8")
    (CARDS_DIR / "bars.svg").write_text(render_bars(data), encoding="utf-8")

    tiles = [
        (
            "BUILD",
            "5",
            "services",
            "Sutradhar multi-agent app,",
            "live on Docker & Caddy.",
            "#2563EB",
            "#1D4ED8",
            "#FFFFFF",
            "#DBEAFE",
            1650,
        ),
        (
            "SOLVE",
            "274",
            "problems",
            "C++ algorithmic solutions",
            "tracked inside Leethub.",
            "#EF4444",
            "#DC2626",
            "#FFFFFF",
            "#FEE2E2",
            1770,
        ),
        (
            "SHIP",
            "17",
            "repos",
            "AI agents, ML pipelines,",
            "MERN & T-SQL warehouses.",
            "#FACC15",
            "#EAB308",
            "#18181B",
            "#422006",
            1890,
        ),
    ]
    for i, t in enumerate(tiles, 1):
        (CARDS_DIR / f"tile-{i}.svg").write_text(render_tile(*t), encoding="utf-8")

    (CARDS_DIR / "coding-header-dark.svg").write_text(render_coding_header("dark"), encoding="utf-8")
    (CARDS_DIR / "coding-header-light.svg").write_text(render_coding_header("light"), encoding="utf-8")

    repos = [
        (
            "Sutradhar",
            "#0F766E",
            "5-service MERN & LangGraph",
            "workspace with Qdrant RAG,",
            "Redis rate limits & Docker.",
            "JavaScript  ·  live",
            2050,
        ),
        (
            "Smart_sort_AI",
            "#2563EB",
            "FastAPI & Gemini 2.5 Flash",
            "waste sorter grounded via",
            "TF-IDF policy retrieval.",
            "Python  ·  FastAPI",
            2150,
        ),
        (
            "Kidney_AI",
            "#EF4444",
            "Renal medical image classifier",
            "with TensorFlow, DVC,",
            "MLflow tracking & Flask.",
            "Jupyter  ·  TensorFlow",
            2250,
        ),
        (
            "Wavechat",
            "#10B981",
            "Real-time chat platform built",
            "with React, Socket.IO,",
            "MongoDB, Zustand & Arcjet.",
            "JavaScript  ·  Socket.IO",
            2350,
        ),
        (
            "Shopeasy BI",
            "#F59E0B",
            "E-commerce funnel & review",
            "sentiment pipeline across",
            "SQL Server, Python & Power BI.",
            "Jupyter  ·  Power BI",
            2450,
        ),
        (
            "DATA-WARE-HOUSE",
            "#8B5CF6",
            "End-to-end T-SQL warehouse",
            "unifying ERP and CRM CSV",
            "datasets with clean DDL.",
            "T-SQL  ·  ETL",
            2550,
        ),
    ]
    for i, r in enumerate(repos, 1):
        (CARDS_DIR / f"repo-{i}.svg").write_text(render_repo_card(*r), encoding="utf-8")

    (CARDS_DIR / "stack.svg").write_text(render_stack(), encoding="utf-8")
    svg_files = sorted(CARDS_DIR.glob("*.svg"))
    for p in svg_files:
        ET.fromstring(p.read_text(encoding="utf-8"))
    print(f"Rendered and XML-validated {len(svg_files)} SVG cards into {CARDS_DIR} (STATIC={int(STATIC)})")


if __name__ == "__main__":
    main()
