"""Render animated (and STATIC=1) SVG profile cards from data/contributions.json and assets/photo.jpg."""

from __future__ import annotations

import base64
import html
import io
import json
import os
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
PHOTO_PATH = ROOT / "assets" / "photo.jpg"
FONTS_DIR = ROOT / "assets" / "fonts"

STATIC = os.environ.get("STATIC", "0") == "1"

# Palette: Warm Paper + Deep Emerald brand accent
BG_CARD = "#FAF8F4"
BORDER = "#E5E0D5"
INK = "#18181B"
MUTED = "#52525B"
BRAND = "#0F766E"
HEAT_COLORS = ["#EBE7DE", "#CCFBF1", "#5EEAD4", "#14B8A6", "#0F766E"]

SUBSET_CHARS = "".join(chr(c) for c in range(32, 127)) + "→←↑↓•·—"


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
      @keyframes fadeIn {
        to { opacity: 1; }
      }
      @keyframes barGrow {
        to { transform: scaleY(1); }
      }
      @keyframes rowPrint {
        to { opacity: 1; }
      }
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
      .serif-it {{ font-family: 'Instrument Serif', Georgia, serif; font-style: italic; fill: {BRAND}; }}
      .mono {{ font-family: 'JetBrains Mono', monospace; }}
      .kicker {{ font-size: 10.5px; letter-spacing: 0.14em; fill: {BRAND}; }}
      .muted {{ font-size: 11px; fill: {MUTED}; }}
      .body {{ font-size: 12px; fill: #3F3F46; }}
      {anim}
      {extra}
    """


def delay_attr(ms: int) -> str:
    return "" if STATIC else f' style="animation-delay:{ms}ms"'


def build_ascii_and_avatar() -> tuple[list[str], str]:
    im = Image.open(PHOTO_PATH).convert("RGB")
    # Small circular avatar data URI
    thumb = im.resize((88, 88), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=88)
    photo_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    # 92-row ASCII portrait with boosted contrast and flattened bright background
    gray = im.convert("L")
    gray = ImageEnhance.Contrast(gray).enhance(1.72)
    gray = ImageEnhance.Sharpness(gray).enhance(1.4)
    arr = np.array(gray, dtype=np.float32)
    arr[arr >= 224] = 255.0

    rows = 92
    # Square photo: compensate monospace char width (~0.57 of line height)
    cols = int(rows / 0.57)
    small = Image.fromarray(arr.astype(np.uint8)).resize((cols, rows), Image.Resampling.LANCZOS)
    sg = np.array(small)
    ramp = "@%#*+=-:. "
    lines = []
    for r in range(rows):
        row_str = "".join(
            ramp[min(len(ramp) - 1, int(sg[r, c] / 256.0 * len(ramp)))]
            for c in range(cols)
        ).rstrip()
        lines.append(row_str)
    return lines, photo_b64


def render_hero(data: dict) -> str:
    w, h = 850, 326
    ascii_lines, photo_b64 = build_ascii_and_avatar()
    row_dy = 3.2
    ascii_x = 516
    ascii_start_y = 22

    row_els = []
    for idx, line in enumerate(ascii_lines):
        esc = html.escape(line) if line else " "
        y = ascii_start_y + idx * row_dy
        cls = "ascii-row" if STATIC else "ascii-row anim-row"
        row_els.append(
            f'<text x="{ascii_x}" y="{y:.2f}" class="{cls}"{delay_attr(idx * 18)}>{esc}</text>'
        )
    ascii_block = "\n    ".join(row_els)

    total = data["total_contributions"]
    extra_css = f"""
      .pill-bg {{ fill: #FFFFFF; stroke: #D6D1C4; stroke-width: 1; }}
      .pill-accent {{ fill: {BRAND}; }}
      .pill-txt {{ font-size: 11px; fill: {INK}; }}
      .pill-txt-w {{ font-size: 11px; fill: {BG_CARD}; }}
      .ascii-row {{ font-family: 'JetBrains Mono', monospace; font-size: 3.15px; fill: {INK}; xml:space: preserve; white-space: pre; }}
    """

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Gaurav Gautam — AI/ML and Full-Stack Developer">
  <defs>
    <clipPath id="avatarClip">
      <circle cx="56" cy="56" r="22" />
    </clipPath>
    <style>{base_styles(extra_css)}</style>
  </defs>

  <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="14" class="card" />
  <line x1="486" y1="22" x2="486" y2="{h-22}" stroke="{BORDER}" stroke-width="1" />

  <g class="fade-up"{delay_attr(50)}>
    <image href="data:image/jpeg;base64,{photo_b64}" x="34" y="34" width="44" height="44" clip-path="url(#avatarClip)" preserveAspectRatio="xMidYMid slice" />
    <circle cx="56" cy="56" r="22" fill="none" stroke="{BRAND}" stroke-width="1.5" />
    <text x="90" y="52" class="mono kicker">GULMOHARGAUTAM2005-BIT</text>
    <text x="90" y="68" class="mono muted">AI/ML &amp; Full-Stack Developer</text>
  </g>

  <g class="fade-up"{delay_attr(180)}>
    <text x="34" y="128" font-size="48" class="serif">Gaurav <tspan class="serif-it">Gautam</tspan></text>
    <text x="34" y="160" class="mono body">Building multi-agent AI, RAG pipelines,</text>
    <text x="34" y="179" class="mono body">and FastAPI / MERN systems.</text>
  </g>

  <g class="fade-up"{delay_attr(300)}>
    <a href="https://github.com/gulmohargautam2005-bit" target="_blank">
      <rect x="34" y="202" width="112" height="28" rx="6" class="pill-accent" />
      <text x="50" y="220" class="mono pill-txt-w">GitHub →</text>
    </a>
    <a href="https://www.linkedin.com/in/gaurav-gautam-61046841a" target="_blank">
      <rect x="156" y="202" width="122" height="28" rx="6" class="pill-bg" />
      <text x="172" y="220" class="mono pill-txt">LinkedIn →</text>
    </a>
    <a href="https://sutradhar.duckdns.org" target="_blank">
      <rect x="288" y="202" width="132" height="28" rx="6" class="pill-bg" />
      <text x="303" y="220" class="mono pill-txt">Sutradhar →</text>
    </a>
  </g>

  <g class="fade-up"{delay_attr(420)}>
    <line x1="34" y1="254" x2="462" y2="254" stroke="{BORDER}" stroke-width="1" />
    <text x="34" y="278" class="mono muted">{total} contributions (last yr)  ·  16 public repos</text>
    <text x="34" y="297" class="mono muted">Python · C++ · FastAPI · React · MongoDB · LangGraph</text>
  </g>

  <g>
    {ascii_block}
  </g>
</svg>
"""


def render_graph(data: dict) -> str:
    w, h = 850, 224
    days = data["days"]
    first_dt = datetime.strptime(days[0]["date"], "%Y-%m-%d")
    # GitHub contribution grid starts on Sunday (Python weekday(): Mon=0..Sun=6 -> (w+1)%7 gives Sun=0..Sat=6)
    lead_pad = (first_dt.weekday() + 1) % 7

    cell = 11.5
    gap = 3.2
    step = cell + gap
    origin_x = 38
    origin_y = 84

    cells_svg = []
    month_labels = []
    seen_months = set()

    for i, d in enumerate(days):
        idx = lead_pad + i
        col = idx // 7
        row = idx % 7
        x = origin_x + col * step
        y = origin_y + row * step
        level = max(0, min(4, int(d["level"])))
        color = HEAT_COLORS[level]
        delay = 850 + col * 14  # starts right after hero text
        cls = "fade-in" if not STATIC else ""
        cls_attr = f' class="{cls}"' if cls else ""
        cells_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="2.2" fill="{color}"{cls_attr}{delay_attr(delay)}><title>{d["date"]}: {d["count"]}</title></rect>'
        )

        ym = d["date"][:7]
        if row == 0 and ym not in seen_months and col >= 0:
            seen_months.add(ym)
            lbl = datetime.strptime(ym, "%Y-%m").strftime("%b")
            # Avoid crowding at the very end
            if x < w - 55:
                month_labels.append(
                    f'<text x="{x:.1f}" y="{origin_y - 9}" class="mono m-lbl">{lbl}</text>'
                )

    legend_items = []
    lx = w - 150
    for idx_l, col_hex in enumerate(HEAT_COLORS):
        legend_items.append(
            f'<rect x="{lx + idx_l * 15}" y="192" width="11" height="11" rx="2" fill="{col_hex}" />'
        )

    extra_css = f"""
      .m-lbl {{ font-size: 9.5px; fill: {MUTED}; }}
    """

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub contribution heatmap">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="14" class="card" />

  <g class="fade-up"{delay_attr(800)}>
    <text x="34" y="34" class="mono kicker">CONTRIBUTION CALENDAR</text>
    <text x="34" y="56" font-size="22" class="serif">{data["total_contributions"]} <tspan class="serif-it">contributions in the last year</tspan></text>
    <text x="{w - 34}" y="46" text-anchor="end" class="mono muted">Updated {data["updated_at"][:10]}</text>
  </g>

  <g>
    {"".join(month_labels)}
    {"".join(cells_svg)}
  </g>

  <g class="fade-up"{delay_attr(1100)}>
    <text x="38" y="201" class="mono m-lbl">Sun → Sat  ·  {data["active_days"]} active days</text>
    <text x="{lx - 34}" y="201" class="mono m-lbl">Less</text>
    {"".join(legend_items)}
    <text x="{lx + 80}" y="201" class="mono m-lbl">More</text>
  </g>
</svg>
"""


def render_bars(data: dict) -> str:
    w, h = 850, 260
    # Show up to last 12 months
    monthly = data["monthly"][-12:]
    max_val = max([m["count"] for m in monthly] + [1])

    chart_x = 42
    chart_y = 104
    chart_h = 106
    slot_w = (w - 84) / len(monthly)
    bar_w = min(38, slot_w * 0.56)

    bars_svg = []
    for i, m in enumerate(monthly):
        cnt = m["count"]
        bh = max(4.0, (cnt / max_val) * chart_h) if cnt > 0 else 2.0
        bx = chart_x + i * slot_w + (slot_w - bar_w) / 2
        by = chart_y + chart_h - bh
        is_peak = cnt == max_val and cnt > 0
        fill = BRAND if is_peak else "#5EEAD4"
        delay = 1450 + i * 55
        cls = "bar-grow" if not STATIC else ""
        cls_attr = f' class="{cls}"' if cls else ""
        bars_svg.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="4" fill="{fill}"{cls_attr}{delay_attr(delay)} />'
        )
        bars_svg.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{by - 6:.1f}" text-anchor="middle" class="mono b-val fade-in"{delay_attr(delay + 180)}>{cnt}</text>'
        )
        bars_svg.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{chart_y + chart_h + 18:.1f}" text-anchor="middle" class="mono b-lbl">{html.escape(m["label"])}</text>'
        )

    busiest = data["busiest_day"]
    busiest_dt = datetime.strptime(busiest["date"], "%Y-%m-%d").strftime("%b %d")

    stats = [
        ("CURRENT STREAK", f'{data["current_streak"]}d'),
        ("LONGEST STREAK", f'{data["longest_streak"]}d'),
        ("ACTIVE DAYS", f'{data["active_days"]}'),
        ("BUSIEST DAY", f'{busiest["count"]} ({busiest_dt})'),
    ]
    stat_pills = []
    sx = 396
    for idx_s, (lbl, val) in enumerate(stats):
        px = sx + idx_s * 107
        stat_pills.append(
            f'<rect x="{px}" y="22" width="100" height="44" rx="7" fill="#FFFFFF" stroke="{BORDER}" stroke-width="1" />'
            f'<text x="{px + 10}" y="38" class="mono s-lbl">{lbl}</text>'
            f'<text x="{px + 10}" y="56" class="mono s-val">{html.escape(val)}</text>'
        )

    extra_css = f"""
      .b-val {{ font-size: 9.5px; fill: {INK}; }}
      .b-lbl {{ font-size: 10px; fill: {MUTED}; }}
      .s-lbl {{ font-size: 8px; letter-spacing: 0.08em; fill: {MUTED}; }}
      .s-val {{ font-size: 12px; fill: {BRAND}; }}
    """

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Monthly contributions and streak metrics">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="14" class="card" />

  <g class="fade-up"{delay_attr(1350)}>
    <text x="34" y="34" class="mono kicker">MONTHLY CADENCE</text>
    <text x="34" y="56" font-size="24" class="serif">Velocity <tspan class="serif-it">&amp; Streaks</tspan></text>
    {"".join(stat_pills)}
  </g>

  <line x1="34" y1="{chart_y + chart_h}" x2="{w - 34}" y2="{chart_y + chart_h}" stroke="{BORDER}" stroke-width="1" />
  <g>
    {"".join(bars_svg)}
  </g>
</svg>
"""


def render_tile(num: str, title_top: str, title_it: str, subtitle: str, url: str, delay_ms: int) -> str:
    w, h = 270, 142
    extra_css = f"""
      .tile-sub {{ font-size: 10.5px; fill: {MUTED}; }}
      .tile-go {{ font-size: 10.5px; fill: {BRAND}; }}
    """
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title_top)} {html.escape(title_it)}">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <a href="{html.escape(url)}" target="_blank">
    <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="12" class="card" />
    <g class="fade-up"{delay_attr(delay_ms)}>
      <text x="20" y="30" class="mono kicker">{html.escape(num)}</text>
      <text x="20" y="64" font-size="25" class="serif">{html.escape(title_top)} <tspan class="serif-it">{html.escape(title_it)}</tspan></text>
      <text x="20" y="92" class="mono tile-sub">{html.escape(subtitle)}</text>
      <line x1="20" y1="108" x2="{w-20}" y2="108" stroke="{BORDER}" stroke-width="1" />
      <text x="20" y="126" class="mono tile-go">Explore →</text>
    </g>
  </a>
</svg>
"""


def render_repo_card(
    name: str,
    tag: str,
    line1: str,
    line2: str,
    stack: str,
    url: str,
    delay_ms: int,
) -> str:
    w, h = 418, 174
    extra_css = f"""
      .badge {{ fill: #FFFFFF; stroke: {BORDER}; stroke-width: 1; }}
      .badge-txt {{ font-size: 9.5px; fill: {BRAND}; }}
      .r-desc {{ font-size: 11.2px; fill: #3F3F46; }}
      .r-stack {{ font-size: 10px; fill: {MUTED}; }}
    """
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Repository {html.escape(name)}">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <a href="{html.escape(url)}" target="_blank">
    <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="12" class="card" />
    <g class="fade-up"{delay_attr(delay_ms)}>
      <circle cx="26" cy="28" r="4" fill="{BRAND}" />
      <text x="38" y="32" class="mono kicker">{html.escape(tag)}</text>
      <rect x="{w - 94}" y="16" width="74" height="22" rx="11" class="badge" />
      <text x="{w - 57}" y="30" text-anchor="middle" class="mono badge-txt">Open →</text>

      <text x="22" y="68" font-size="28" class="serif">{html.escape(name)}</text>
      <text x="22" y="96" class="mono r-desc">{html.escape(line1)}</text>
      <text x="22" y="114" class="mono r-desc">{html.escape(line2)}</text>

      <line x1="22" y1="134" x2="{w - 22}" y2="134" stroke="{BORDER}" stroke-width="1" />
      <text x="22" y="154" class="mono r-stack">{html.escape(stack)}</text>
    </g>
  </a>
</svg>
"""


def render_stack() -> str:
    w, h = 850, 128
    tools = [
        "Python", "C++", "JavaScript", "React", "Node.js", "Express",
        "FastAPI", "LangGraph", "MongoDB", "Redis", "Qdrant", "Docker",
        "TensorFlow", "MLflow", "DVC", "Socket.IO",
    ]
    pills = []
    # Lay out cleanly in 2 rows of 8
    x = 34
    y = 60
    for idx, t in enumerate(tools):
        pw = max(62, len(t) * 7.2 + 22)
        if x + pw > w - 34:
            x = 34
            y += 32
        delay = 2850 + idx * 35
        cls = "fade-in" if not STATIC else ""
        cls_attr = f' class="{cls}"' if cls else ""
        pills.append(
            f'<g{cls_attr}{delay_attr(delay)}>'
            f'<rect x="{x:.1f}" y="{y}" width="{pw:.1f}" height="24" rx="6" fill="#FFFFFF" stroke="{BORDER}" stroke-width="1" />'
            f'<text x="{x + pw / 2:.1f}" y="{y + 15.5}" text-anchor="middle" class="mono t-txt">{html.escape(t)}</text>'
            f'</g>'
        )
        x += pw + 8

    extra_css = f"""
      .t-txt {{ font-size: 10.5px; fill: {INK}; }}
    """
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Tech stack">
  <defs><style>{base_styles(extra_css)}</style></defs>
  <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="14" class="card" />
  <g class="fade-up"{delay_attr(2800)}>
    <text x="34" y="34" class="mono kicker">TECH STACK  ·  TOOLS I ACTUALLY SHIP WITH</text>
  </g>
  {"".join(pills)}
</svg>
"""


def main() -> None:
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))

    (CARDS_DIR / "hero.svg").write_text(render_hero(data), encoding="utf-8")
    (CARDS_DIR / "graph.svg").write_text(render_graph(data), encoding="utf-8")
    (CARDS_DIR / "bars.svg").write_text(render_bars(data), encoding="utf-8")

    tiles = [
        (
            "01 / AGENTS & RAG",
            "AI",
            "Systems",
            "LangGraph · Qdrant · Gemini · Groq",
            "https://sutradhar.duckdns.org",
            2000,
        ),
        (
            "02 / WEB & REALTIME",
            "Full",
            "Stack",
            "React · Node · FastAPI · Socket.IO",
            "https://github.com/gulmohargautam2005-bit/Wavechat",
            2140,
        ),
        (
            "03 / VISION & MLOPS",
            "Applied",
            "ML",
            "TensorFlow · MLflow · DVC · Flask",
            "https://github.com/gulmohargautam2005-bit/Kidney_AI",
            2280,
        ),
    ]
    for i, t in enumerate(tiles, 1):
        (CARDS_DIR / f"tile-{i}.svg").write_text(render_tile(*t), encoding="utf-8")

    repos = [
        (
            "Sutradhar",
            "MULTI-AGENT SAAS",
            "5 Express microservices with 7 LangGraph",
            "agents, Qdrant RAG, Redis & Razorpay billing.",
            "React · Node · LangGraph · Docker · Redis",
            "https://sutradhar.duckdns.org",
            2450,
        ),
        (
            "Smart_sort_AI",
            "1M1B AI SUSTAINABILITY",
            "Multimodal, policy-grounded waste segregation",
            "and recycling advisor built in Python.",
            "Python · Multimodal AI · Sustainability",
            "https://github.com/gulmohargautam2005-bit/Smart_sort_AI",
            2570,
        ),
        (
            "Kidney_AI",
            "DEEP LEARNING & MLOPS",
            "End-to-end kidney disease classification with",
            "experiment tracking and data versioning.",
            "Python · Jupyter · MLflow · DVC",
            "https://github.com/gulmohargautam2005-bit/Kidney_AI",
            2690,
        ),
        (
            "Wavechat",
            "REALTIME MESSAGING",
            "Full-stack live chat app with Socket.IO,",
            "JWT auth, Arcjet protection & media uploads.",
            "React · Express · Socket.IO · MongoDB",
            "https://github.com/gulmohargautam2005-bit/Wavechat",
            2810,
        ),
    ]
    for i, r in enumerate(repos, 1):
        (CARDS_DIR / f"repo-{i}.svg").write_text(render_repo_card(*r), encoding="utf-8")

    (CARDS_DIR / "stack.svg").write_text(render_stack(), encoding="utf-8")
    print(f"Rendered 11 SVG cards into {CARDS_DIR} (STATIC={int(STATIC)})")


if __name__ == "__main__":
    main()
