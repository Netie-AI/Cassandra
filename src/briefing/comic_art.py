"""
briefing/comic_art.py: drawing for the weekly comic (pure SVG, no images fetched).

Canvas 1200 x 1540: a title banner, four panels (2 x 2), a footer. Every panel has a full
background scene, both characters with a mood (the speaker in front), a speech bubble whose tail
points at the speaker, and an optional sound effect. Text is sized to fit its bubble.

Characters (original): 小卡, a brown owl analyst with round glasses and a red scarf; 阿克, a
light-grey robot with a screen face.
"""
from __future__ import annotations

import datetime as dt
from html import escape

INK = "#1b1b1f"
PAPER = "#fffdf7"
RED = "#d6453d"
YELLOW = "#ffd23f"
CYAN = "#5ee6ff"
FONT = "'Noto Sans CJK SC','Source Han Sans SC','WenQuanYi Zen Hei','Microsoft YaHei',sans-serif"

MOODS = ("happy", "surprised", "thinking", "calm", "worried", "excited")
SCENES = ("office", "city", "servers", "market_up", "market_down", "factory", "lab", "globe", "calm")

W, H = 1200, 1540
HEAD, GAP, PW, PH = 190, 22, 568, 620          # banner height, gutter, panel size
GROUND = 500                                    # characters stand on this y inside a panel


# --------------------------------------------------------------------------- #
# Characters. (cx, base) is the point between the feet; s scales; face = 1 looks right, -1 left.
# --------------------------------------------------------------------------- #
def _wings(mood: str, s: float, face: int) -> str:
    """Owl wing paths for a pose. Coordinates relative to the body centre at (0, -110)."""
    body = "#7a4a2b"
    up = f'<path d="M-62 -120 Q-112 -190 -86 -236 Q-62 -186 -40 -140Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
    up_r = f'<path d="M62 -120 Q112 -190 86 -236 Q62 -186 40 -140Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
    down = f'<path d="M-60 -140 Q-96 -90 -70 -40 Q-50 -80 -40 -120Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
    down_r = f'<path d="M60 -140 Q96 -90 70 -40 Q50 -80 40 -120Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
    chin = f'<path d="M58 -132 Q96 -150 70 -186 Q40 -176 34 -150Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
    if mood in ("surprised", "excited"):
        return up + up_r
    if mood == "happy":
        return down + (up_r if face > 0 else up.replace("M-62", "M-62"))
    if mood == "thinking":
        return down + chin
    if mood == "worried":
        return (f'<path d="M-60 -140 Q-40 -90 -6 -96 Q-30 -120 -40 -130Z" fill="{body}" stroke="{INK}" stroke-width="5"/>'
                f'<path d="M60 -140 Q40 -90 6 -96 Q30 -120 40 -130Z" fill="{body}" stroke="{INK}" stroke-width="5"/>')
    return down + down_r


def owl(cx: float, base: float, mood: str, s: float = 1.0, face: int = 1) -> str:
    """小卡."""
    body, belly, beak = "#7a4a2b", "#f6e2c4", "#f2a541"
    # eyes by mood: pupils, lids, brows
    look = 7 * face
    if mood == "happy":
        eyes = (f'<path d="M-46 -214 Q-30 -232 -14 -214" stroke="{INK}" stroke-width="7" fill="none" stroke-linecap="round"/>'
                f'<path d="M14 -214 Q30 -232 46 -214" stroke="{INK}" stroke-width="7" fill="none" stroke-linecap="round"/>')
    elif mood == "calm":
        eyes = (f'<circle cx="{-30 + look}" cy="-212" r="9" fill="{INK}"/><circle cx="{30 + look}" cy="-212" r="9" fill="{INK}"/>'
                f'<circle cx="{-27 + look}" cy="-215" r="3" fill="#fff"/><circle cx="{33 + look}" cy="-215" r="3" fill="#fff"/>')
    elif mood == "surprised":
        eyes = (f'<circle cx="-30" cy="-214" r="13" fill="{INK}"/><circle cx="30" cy="-214" r="13" fill="{INK}"/>'
                f'<circle cx="-26" cy="-219" r="4" fill="#fff"/><circle cx="34" cy="-219" r="4" fill="#fff"/>')
    elif mood == "thinking":
        eyes = (f'<circle cx="-24" cy="-224" r="10" fill="{INK}"/><circle cx="36" cy="-224" r="10" fill="{INK}"/>'
                f'<path d="M-50 -250 Q-30 -258 -12 -248" stroke="{INK}" stroke-width="6" fill="none" stroke-linecap="round"/>')
    elif mood == "worried":
        eyes = (f'<circle cx="-30" cy="-208" r="10" fill="{INK}"/><circle cx="30" cy="-208" r="10" fill="{INK}"/>'
                f'<path d="M-48 -244 L-14 -236 M48 -244 L14 -236" stroke="{INK}" stroke-width="6" stroke-linecap="round"/>')
    else:   # excited
        star = "M0 -11 L3 -3 L11 -3 L5 2 L7 10 L0 5 L-7 10 L-5 2 L-11 -3 L-3 -3Z"
        eyes = (f'<path transform="translate(-30 -214) scale(1.4)" d="{star}" fill="{INK}"/>'
                f'<path transform="translate(30 -214) scale(1.4)" d="{star}" fill="{INK}"/>')
    blush = (f'<ellipse cx="-50" cy="-178" rx="12" ry="7" fill="#ff9aa2" opacity=".8"/>'
             f'<ellipse cx="50" cy="-178" rx="12" ry="7" fill="#ff9aa2" opacity=".8"/>') if mood in ("happy", "excited") else ""
    mouth = {"surprised": f'<ellipse cx="0" cy="-160" rx="8" ry="10" fill="{INK}"/>',
             "calm": f'<path d="M-9 -160 Q0 -154 9 -160" stroke="{INK}" stroke-width="4" fill="none" stroke-linecap="round"/>',
             "worried": f'<path d="M-10 -156 Q0 -164 10 -156" stroke="{INK}" stroke-width="5" fill="none"/>'}.get(mood, "")
    return (f'<g transform="translate({cx} {base}) scale({s})">'
            f'<ellipse cx="0" cy="4" rx="70" ry="12" fill="#000" opacity=".15"/>'
            f'<path d="M-22 0 l-12 -18 M-22 0 l0 -20 M-22 0 l12 -18 M22 0 l-12 -18 M22 0 l0 -20 M22 0 l12 -18" '
            f'stroke="{beak}" stroke-width="6" stroke-linecap="round"/>'
            f'<path d="M-74 -150 Q-84 -20 0 -14 Q84 -20 74 -150 Q70 -250 0 -262 Q-70 -250 -74 -150Z" fill="{body}" '
            f'stroke="{INK}" stroke-width="6"/>'
            f'<path d="M-46 -120 Q-50 -30 0 -26 Q50 -30 46 -120 Q30 -150 0 -150 Q-30 -150 -46 -120Z" fill="{belly}"/>'
            f'<path d="M-30 -110 q8 8 16 0 M-8 -110 q8 8 16 0 M14 -110 q8 8 16 0 M-20 -86 q8 8 16 0 M4 -86 q8 8 16 0 '
            f'M-8 -62 q8 8 16 0" stroke="#d9b98e" stroke-width="4" fill="none"/>'
            f'<path d="M-60 -246 L-74 -292 L-34 -258Z M60 -246 L74 -292 L34 -258Z" fill="{body}" stroke="{INK}" '
            f'stroke-width="5" stroke-linejoin="round"/>'
            f'<circle cx="-30" cy="-214" r="27" fill="#fff" stroke="{INK}" stroke-width="5"/>'
            f'<circle cx="30" cy="-214" r="27" fill="#fff" stroke="{INK}" stroke-width="5"/>'
            f'<path d="M-3 -214 h6" stroke="{INK}" stroke-width="5"/>'
            f'{eyes}{blush}'
            f'<path d="M-11 -186 L0 -168 L11 -186Z" fill="{beak}" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>'
            f'{mouth}'
            f'<path d="M-56 -150 Q0 -128 56 -150 L52 -134 Q0 -112 -52 -134Z" fill="{RED}" stroke="{INK}" stroke-width="4"/>'
            f'<path d="M30 -136 l14 40 l-20 -4Z" fill="{RED}" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>'
            f'{_wings(mood, s, face)}</g>')


def robot(cx: float, base: float, mood: str, s: float = 1.0, face: int = 1) -> str:
    """阿克."""
    shell, shade = "#d7dfe9", "#aebdcd"
    if mood == "happy":
        eyes = (f'<path d="M-40 -210 Q-28 -226 -16 -210 M16 -210 Q28 -226 40 -210" stroke="{CYAN}" stroke-width="7" '
                f'fill="none" stroke-linecap="round"/>')
    elif mood == "surprised":
        eyes = f'<circle cx="-28" cy="-212" r="13" fill="none" stroke="{CYAN}" stroke-width="6"/><circle cx="28" cy="-212" r="13" fill="none" stroke="{CYAN}" stroke-width="6"/>'
    elif mood == "thinking":
        eyes = (f'<path d="M-40 -212 h24" stroke="{CYAN}" stroke-width="7" stroke-linecap="round"/>'
                f'<circle cx="28" cy="-214" r="9" fill="{CYAN}"/>'
                f'<text x="70" y="-282" font-size="44" font-weight="900" fill="{INK}" font-family="{FONT}">?</text>')
    elif mood == "calm":
        eyes = f'<path d="M-40 -212 h24 M16 -212 h24" stroke="{CYAN}" stroke-width="7" stroke-linecap="round"/>'
    elif mood == "worried":
        eyes = (f'<path d="M-40 -206 L-16 -216 M16 -216 L40 -206" stroke="{CYAN}" stroke-width="7" stroke-linecap="round"/>'
                f'<path d="M64 -250 q6 14 0 20 q-6 -6 0 -20Z" fill="#7cc6ff"/>')
    else:   # excited
        star = "M0 -12 L3.5 -3.5 L12 -3.5 L5.5 2 L8 11 L0 6 L-8 11 L-5.5 2 L-12 -3.5 L-3.5 -3.5Z"
        eyes = (f'<path transform="translate(-28 -212) scale(1.2)" d="{star}" fill="{YELLOW}"/>'
                f'<path transform="translate(28 -212) scale(1.2)" d="{star}" fill="{YELLOW}"/>')
    mouth = {"happy": f'<path d="M-14 -186 Q0 -176 14 -186" stroke="{CYAN}" stroke-width="5" fill="none" stroke-linecap="round"/>',
             "excited": f'<path d="M-16 -188 Q0 -170 16 -188Z" fill="{CYAN}"/>',
             "surprised": f'<circle cx="0" cy="-182" r="7" fill="none" stroke="{CYAN}" stroke-width="5"/>',
             "worried": f'<path d="M-12 -180 Q0 -190 12 -180" stroke="{CYAN}" stroke-width="5" fill="none" stroke-linecap="round"/>'
             }.get(mood, f'<path d="M-12 -184 h24" stroke="{CYAN}" stroke-width="5" stroke-linecap="round"/>')
    arm = {"surprised": ("M-66 -110 L-100 -170", "M66 -110 L100 -170"),
           "excited": ("M-66 -110 L-104 -176", "M66 -110 L104 -176"),
           "happy": ("M-66 -110 L-92 -60", f"M66 -110 L{104 if face > 0 else 92} {-170 if face > 0 else -60}"),
           "thinking": ("M-66 -110 L-92 -60", "M66 -110 Q96 -140 48 -170"),
           "worried": ("M-66 -110 Q-40 -70 -14 -84", "M66 -110 Q40 -70 14 -84"),
           }.get(mood, ("M-66 -110 L-92 -60", "M66 -110 L92 -60"))
    hands = "".join(f'<circle cx="{p.split()[-2].lstrip("LQ")}" cy="{p.split()[-1]}" r="13" fill="{shade}" stroke="{INK}" stroke-width="5"/>'
                    for p in arm)
    return (f'<g transform="translate({cx} {base}) scale({s})">'
            f'<ellipse cx="0" cy="4" rx="70" ry="12" fill="#000" opacity=".15"/>'
            f'<rect x="-40" y="-40" width="22" height="40" rx="8" fill="{shade}" stroke="{INK}" stroke-width="5"/>'
            f'<rect x="18" y="-40" width="22" height="40" rx="8" fill="{shade}" stroke="{INK}" stroke-width="5"/>'
            + "".join(f'<path d="{p}" stroke="{INK}" stroke-width="16" stroke-linecap="round" fill="none"/>'
                      f'<path d="{p}" stroke="{shade}" stroke-width="8" stroke-linecap="round" fill="none"/>' for p in arm)
            + hands +
            f'<rect x="-66" y="-150" width="132" height="116" rx="30" fill="{shell}" stroke="{INK}" stroke-width="6"/>'
            f'<rect x="-30" y="-122" width="60" height="44" rx="10" fill="{shade}" stroke="{INK}" stroke-width="4"/>'
            f'<circle cx="0" cy="-100" r="10" fill="{RED}"/><circle cx="-3" cy="-103" r="3" fill="#fff"/>'
            f'<line x1="0" y1="-262" x2="0" y2="-292" stroke="{INK}" stroke-width="6"/>'
            f'<circle cx="0" cy="-298" r="11" fill="{RED}" stroke="{INK}" stroke-width="4"/>'
            f'<rect x="-84" y="-266" width="168" height="120" rx="34" fill="{shell}" stroke="{INK}" stroke-width="6"/>'
            f'<rect x="-66" y="-250" width="132" height="88" rx="22" fill="#18243a" stroke="{INK}" stroke-width="4"/>'
            f'<rect x="-96" y="-228" width="14" height="40" rx="6" fill="{shade}" stroke="{INK}" stroke-width="4"/>'
            f'<rect x="82" y="-228" width="14" height="40" rx="6" fill="{shade}" stroke="{INK}" stroke-width="4"/>'
            f'<g transform="scale({face} 1)">{eyes}</g>{mouth}</g>')


# --------------------------------------------------------------------------- #
# Scenes: full-panel backgrounds, PW x PH, drawn behind the characters
# --------------------------------------------------------------------------- #
def scene(kind: str, uid: str) -> str:
    floor = f'<rect x="0" y="{GROUND}" width="{PW}" height="{PH - GROUND}" fill="#e7dccb"/>' \
            f'<line x1="0" y1="{GROUND}" x2="{PW}" y2="{GROUND}" stroke="{INK}" stroke-width="4"/>'
    if kind == "city":
        b = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{GROUND - y}" fill="{c}" stroke="{INK}" stroke-width="3"/>'
                    + "".join(f'<rect x="{x + 12 + i * 22}" y="{y + 18 + j * 30}" width="10" height="14" fill="#fff4b8"/>'
                              for i in range(max(1, (w - 20) // 22)) for j in range((GROUND - y - 30) // 30))
                    for x, y, w, c in ((10, 250, 90, "#8fb3d9"), (110, 180, 110, "#6f95c2"), (230, 290, 80, "#a7c4e4"),
                                       (320, 210, 120, "#7aa1cf"), (450, 270, 110, "#94b6dc")))
        return (f'<defs><linearGradient id="sky{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8ec5ff"/>'
                f'<stop offset="1" stop-color="#e8f4ff"/></linearGradient></defs>'
                f'<rect width="{PW}" height="{PH}" fill="url(#sky{uid})"/><circle cx="470" cy="120" r="44" fill="#fff3b0"/>'
                f'{b}{floor.replace("#e7dccb", "#cfd6dd")}')
    if kind == "servers":
        racks = "".join(f'<rect x="{x}" y="120" width="96" height="{GROUND - 120}" rx="6" fill="#26324a" stroke="#0e1524" stroke-width="4"/>'
                        + "".join(f'<rect x="{x + 10}" y="{136 + k * 34}" width="76" height="22" rx="4" fill="#33415e"/>'
                                  f'<circle cx="{x + 22}" cy="{147 + k * 34}" r="4" fill="{("#4ade80", CYAN, YELLOW)[(k + x) % 3]}"/>'
                                  for k in range(10))
                        for x in (14, 124, 344, 454))
        return f'<rect width="{PW}" height="{PH}" fill="#121b2c"/>{racks}' + floor.replace("#e7dccb", "#2b364d")
    if kind in ("market_up", "market_down"):
        up = kind == "market_up"
        col = "#22c55e" if up else RED
        pts = "40 300 110 270 170 285 240 220 300 240 370 160 440 120 520 90" if up else \
              "40 110 110 150 170 130 240 200 300 180 370 260 440 290 520 320"
        bars = "".join(f'<rect x="{50 + i * 58}" y="{(330 - i * 22) if up else (190 + i * 18)}" width="22" height="{40 + (i % 3) * 18}" '
                       f'fill="{("#22c55e" if (i % 3) else RED) if up else (RED if (i % 3) else "#22c55e")}" opacity=".55"/>' for i in range(8))
        return (f'<rect width="{PW}" height="{PH}" fill="#f2efe8"/>'
                f'<rect x="24" y="40" width="{PW - 48}" height="360" rx="14" fill="#101827" stroke="{INK}" stroke-width="6"/>'
                + "".join(f'<line x1="40" y1="{80 + i * 70}" x2="{PW - 40}" y2="{80 + i * 70}" stroke="#25324a" stroke-width="2"/>' for i in range(5))
                + bars + f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="9" stroke-linejoin="round"/>'
                f'<path d="{"M500 70 l36 4 l-14 30Z" if up else "M500 340 l36 -4 l-14 -30Z"}" fill="{col}"/>' + floor)
    if kind == "factory":
        return (f'<rect width="{PW}" height="{PH}" fill="#e9eef3"/>'
                f'<path d="M0 260 L120 200 L120 260 L240 200 L240 260 L360 200 L360 260 L480 200 L480 260 L{PW} 230 V{GROUND} H0Z" '
                f'fill="#cdd6df" stroke="{INK}" stroke-width="4"/>'
                f'<rect x="40" y="430" width="{PW - 80}" height="34" rx="16" fill="#5b6675" stroke="{INK}" stroke-width="4"/>'
                + "".join(f'<rect x="{80 + i * 90}" y="398" width="54" height="32" rx="4" fill="{YELLOW}" stroke="{INK}" stroke-width="3"/>' for i in range(5))
                + f'<path d="M470 430 L470 330 L410 280 L380 300" stroke="#f97316" stroke-width="22" stroke-linecap="round" fill="none"/>'
                f'<circle cx="470" cy="330" r="16" fill="{INK}"/>' + floor)
    if kind == "lab":
        flasks = "".join(f'<path d="M{x} 250 h28 v50 l36 70 h-100 l36 -70Z" fill="{c}" stroke="{INK}" stroke-width="4" opacity=".9"/>'
                         for x, c in ((60, "#a78bfa"), (200, "#5eead4"), (340, "#fda4af")))
        return (f'<rect width="{PW}" height="{PH}" fill="#e6fbf4"/>'
                f'<rect x="20" y="370" width="{PW - 40}" height="18" fill="#9aa9b9" stroke="{INK}" stroke-width="3"/>{flasks}'
                '' + floor)
    if kind == "globe":
        stars = "".join(f'<circle cx="{(i * 97) % PW}" cy="{(i * 61) % 300 + 20}" r="{1 + i % 3}" fill="#fff"/>' for i in range(40))
        return (f'<rect width="{PW}" height="{PH}" fill="#0f1b3d"/>{stars}'
                f'<circle cx="{PW / 2}" cy="320" r="130" fill="#3b82f6" stroke="{INK}" stroke-width="6"/>'
                f'<path d="M{PW / 2 - 80} 250 q40 -30 80 0 q20 40 -20 60 q-50 10 -60 -60Z M{PW / 2 + 20} 340 q50 -20 70 20 '
                f'q-10 50 -60 40 q-30 -20 -10 -60Z" fill="#4ade80" stroke="{INK}" stroke-width="4"/>'
                f'<ellipse cx="{PW / 2}" cy="320" rx="210" ry="38" fill="none" stroke="{YELLOW}" stroke-width="5" '
                f'stroke-dasharray="14 12"/>' + floor.replace("#e7dccb", "#1d2b52"))
    if kind == "calm":
        return (f'<defs><linearGradient id="dusk{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb37a"/>'
                f'<stop offset="1" stop-color="#ffe7c2"/></linearGradient></defs>'
                f'<rect width="{PW}" height="{PH}" fill="url(#dusk{uid})"/><circle cx="{PW / 2}" cy="330" r="110" fill="#ff7a59"/>'
                f'<path d="M0 380 Q140 300 280 370 Q420 430 {PW} 340 V{GROUND} H0Z" fill="#8cc084" stroke="{INK}" stroke-width="4"/>'
                + floor.replace("#e7dccb", "#a8d39b"))
    # office
    return (f'<rect width="{PW}" height="{PH}" fill="#fde9d6"/>'
            f'<rect x="300" y="210" width="230" height="190" rx="8" fill="#a9d6ff" stroke="{INK}" stroke-width="6"/>'
            f'<path d="M300 340 l40 -40 l30 20 l40 -60 l40 50 l40 -30 l40 30 V400 H300Z" fill="#6f95c2"/>'
            f'<line x1="415" y1="210" x2="415" y2="400" stroke="{INK}" stroke-width="5"/>'
            f'<rect x="30" y="230" width="150" height="110" rx="6" fill="#fff" stroke="{INK}" stroke-width="5"/>'
            f'<polyline points="45 320 80 290 110 305 160 250" fill="none" stroke="#22c55e" stroke-width="6"/>'
            f'<rect x="20" y="420" width="{PW - 40}" height="26" rx="6" fill="#c08457" stroke="{INK}" stroke-width="4"/>' + floor)


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #
def _units(ch: str) -> float:
    return 1.0 if ord(ch) > 0x2E7F else 0.56


def fit(text: str, box_w: float, max_lines: int = 4) -> tuple[int, list[str]]:
    """Largest font size (40 down to 24) at which `text` wraps into at most max_lines lines."""
    for fs in range(40, 23, -2):
        per = box_w / fs
        lines, cur, u = [], "", 0.0
        for ch in text:
            if u + _units(ch) > per and cur:
                if ch in "，。！？、：；）》」":            # never start a line with closing punctuation
                    cur, u = cur + ch, u + _units(ch)
                    continue
                lines.append(cur)
                cur, u = "", 0.0
            cur, u = cur + ch, u + _units(ch)
        lines.append(cur)
        if len(lines) <= max_lines:
            return fs, lines
    return 24, lines[:max_lines]


def bubble_bottom(text: str) -> int:
    fs, lines = fit(text, PW - 52 - 56)
    return 24 + 36 + int(fs * 1.32) * len(lines)


def bubble(text: str, tail_x: float, tail_y: float) -> str:
    """Speech bubble across the top of a panel, tail pointing at (tail_x, tail_y)."""
    bx, by, bw = 26, 24, PW - 52
    fs, lines = fit(text, bw - 56)
    bh = 36 + int(fs * 1.32) * len(lines)
    tx = min(max(tail_x, bx + 70), bx + bw - 70)
    tail = (f'<path d="M{tx - 26} {by + bh - 4} Q{tx - 6} {by + bh + 30} {tail_x} {tail_y} '
            f'Q{tx + 20} {by + bh + 16} {tx + 26} {by + bh - 4}Z" fill="#fff" stroke="{INK}" stroke-width="5" '
            f'stroke-linejoin="round"/>')
    txt = "".join(f'<text x="{bx + 28}" y="{by + 26 + fs + j * int(fs * 1.32)}" font-size="{fs}" font-weight="700" '
                  f'fill="{INK}" font-family="{FONT}">{escape(ln)}</text>' for j, ln in enumerate(lines))
    return (f'<rect x="{bx + 6}" y="{by + 8}" width="{bw}" height="{bh}" rx="34" fill="{INK}" opacity=".18"/>'
            f'{tail}<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="34" fill="#fff" stroke="{INK}" stroke-width="5"/>'
            f'<path d="M{tx - 22} {by + bh - 3} H{tx + 22}" stroke="#fff" stroke-width="8"/>{txt}')


def sfx(word: str, x: float, y: float, tilt: int) -> str:
    if not word:
        return ""
    return (f'<text x="{x}" y="{y}" transform="rotate({tilt} {x} {y})" font-size="54" font-weight="900" '
            f'font-family="{FONT}" fill="{YELLOW}" stroke="{INK}" stroke-width="7" paint-order="stroke" '
            f'text-anchor="middle">{escape(word)}</text>')


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
def panel(i: int, p: dict, names: tuple[str, str]) -> str:
    """One panel. The speaker stands in front, nearer the bubble tail; the other listens, calm."""
    owl_speaks = p["who"] == names[0]
    owl_x, bot_x = (170, 410) if i % 2 == 0 else (400, 160)
    owl_mood = p["mood"] if owl_speaks else ("happy" if p["mood"] in ("excited", "happy") else "calm")
    bot_mood = p["mood"] if not owl_speaks else ("happy" if p["mood"] in ("excited", "happy") else "calm")
    owl_s, bot_s = (1.0, 0.86) if owl_speaks else (0.86, 1.0)
    chars = [(owl_s, owl(owl_x, GROUND + 70, owl_mood, owl_s, 1 if owl_x < bot_x else -1)),
             (bot_s, robot(bot_x, GROUND + 70, bot_mood, bot_s, 1 if bot_x < owl_x else -1))]
    chars.sort(key=lambda c: c[0])                                     # speaker drawn last, in front
    head_x, head_y = (owl_x, GROUND + 70 - 300 * owl_s) if owl_speaks else (bot_x, GROUND + 70 - 310 * bot_s)
    halftone = f'<rect width="{PW}" height="{PH}" fill="url(#dots)" opacity=".35"/>'
    return (f'<g clip-path="url(#clip)">{scene(p["scene"], str(i))}{halftone}'
            f'{"".join(c[1] for c in chars)}'
            f'{sfx(p.get("sfx", ""), PW / 2, bubble_bottom(p["says"]) + 70, -8 if i % 2 == 0 else 8)}'
            f'{bubble(p["says"], head_x, head_y)}</g>'
            f'<rect width="{PW}" height="{PH}" rx="18" fill="none" stroke="{INK}" stroke-width="8"/>')


def render_svg(script: dict, day: dt.date, names: tuple[str, str] = ("小卡", "阿克")) -> str:
    week = day.isocalendar()
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             f'<defs><pattern id="dots" width="12" height="12" patternUnits="userSpaceOnUse">'
             f'<circle cx="3" cy="3" r="1.6" fill="{INK}" opacity=".25"/></pattern>'
             f'<clipPath id="clip"><rect width="{PW}" height="{PH}" rx="18"/></clipPath></defs>',
             f'<rect width="{W}" height="{H}" fill="{PAPER}"/>',
             f'<rect x="0" y="0" width="{W}" height="{HEAD - 20}" fill="{INK}"/>',
             f'<rect x="28" y="30" width="290" height="54" rx="27" fill="{YELLOW}"/>',
             f'<text x="173" y="67" font-size="28" font-weight="900" text-anchor="middle" fill="{INK}" font-family="{FONT}">'
             f'每周漫画 · 第{week[1]}周</text>',
             f'<text x="{W - 30}" y="67" font-size="26" text-anchor="end" fill="#c9c9d1" font-family="{FONT}">'
             f'CASSANDRA · {escape(day.strftime("%d %b %Y"))}</text>',
             f'<text x="30" y="146" font-size="58" font-weight="900" fill="#fff" font-family="{FONT}">'
             f'{escape(script["title"])}</text>']
    for i, p in enumerate(script["panels"]):
        x = (W - 2 * PW - GAP) / 2 + (i % 2) * (PW + GAP)
        y = HEAD + (i // 2) * (PH + GAP)
        parts.append(f'<g transform="translate({x} {y})">{panel(i, p, names)}</g>')
    foot = HEAD + 2 * PH + GAP + 44
    parts.append(f'<text x="30" y="{foot}" font-size="22" fill="#6b6b73" font-family="{FONT}">'
                 f'原创角色：小卡（猫头鹰分析师）与阿克（机器人）。内容依据本周新闻，不构成投资建议。</text></svg>')
    return "".join(parts)
