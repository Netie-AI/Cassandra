#!/usr/bin/env python3
"""Build one Cassandra edition: pictures, email HTML (cid images) and web HTML (EN/ZH switch)."""
import html, json, os, sys
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

ROOT = os.path.dirname(os.path.abspath(__file__))  # fonts/ is fetched by fetch_fonts.sh
OUT = os.path.join(ROOT, "out")
IMG = os.path.join(OUT, "img")
os.makedirs(IMG, exist_ok=True)
E = json.load(open(os.path.join(ROOT, "edition.json"), encoding="utf-8"))

PAPER, INK, MUTE, RULE = "#fbfaf6", "#1a1a1a", "#5f5b52", "#c9c4b5"
DOWN, UP = "#8f2d2d", "#2f5d3a"
GOTHIC = os.path.join(ROOT, "fonts", "UnifrakturMaguntia-Book.ttf")
OSR = os.path.join(ROOT, "fonts", "OldStandard-Regular.ttf")
OSB = os.path.join(ROOT, "fonts", "OldStandard-Bold.ttf")
CJK = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"
for f in (OSR, OSB):
    fm.fontManager.addfont(f)
fm.fontManager.addfont(CJK)


def esc(s):
    return html.escape(s, quote=True)


# ---------- pictures ----------
def plate(text, path, size, h, w=1200, pad=0):
    """Gothic lettering on paper, centred, with optional rules. 2x pixels, shown at half size."""
    f = ImageFont.truetype(GOTHIC, size)
    im = Image.new("RGB", (w, h), PAPER)
    d = ImageDraw.Draw(im)
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text(((w - (r - l)) / 2 - l, (h - (b - t)) / 2 - t + pad), text, font=f, fill=INK)
    im.save(path, optimize=True)


def head_plate(text, path):
    f = ImageFont.truetype(GOTHIC, 58)
    im = Image.new("RGB", (1128, 84), PAPER)
    d = ImageDraw.Draw(im)
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text((-l, (84 - (b - t)) / 2 - t), text, font=f, fill=INK)
    im = im.crop((0, 0, min(1128, r - l + 8), 84))
    im.save(path, optimize=True)


def style(ax, lang):
    fam = "Noto Serif CJK SC" if lang in ("zh", "bi") else "Old Standard TT"
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(RULE)
    ax.tick_params(colors=INK, length=0, labelsize=11)
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontfamily(fam)
    ax.set_facecolor(PAPER)
    return fam


def hbar(rows, path, lang, xlabel):
    fig, ax = plt.subplots(figsize=(6, 0.27 * len(rows) + 0.35), dpi=200)
    fig.patch.set_facecolor(PAPER)
    names = [r[0] for r in rows][::-1]
    vals = [r[1] for r in rows][::-1]
    cols = [UP if v >= 0 else DOWN for v in vals]
    ax.barh(names, vals, color=cols, height=0.7)
    ax.axvline(0, color=INK, lw=0.8)
    lo = min(vals + [0]); hi = max(vals + [0])
    span = hi - lo
    ax.set_xlim(lo - span * 0.22, hi + span * 0.22 + 0.3)
    fam = style(ax, lang)
    for i, v in enumerate(vals):
        ax.text(v + (0.08 if v >= 0 else -0.08), i, ("%+.2f%%" % v).replace("-", "−"),
                va="center", ha="left" if v >= 0 else "right", fontsize=10, color=INK, family=fam)
    ax.set_xticks([])
    ax.grid(False)
    fig.tight_layout()
    fig.savefig(path, facecolor=PAPER)
    plt.close(fig)


def power(path, lang):
    regions = {"en": ["World", "United States", "China"], "zh": ["全球", "美国", "中国"], "bi": ["World 全球", "US 美国", "China 中国"]}[lang]
    y25, y30 = [485, 224, 117], [950, 426, 277]
    fig, ax = plt.subplots(figsize=(6, 1.9), dpi=200)
    fig.patch.set_facecolor(PAPER)
    import numpy as np
    y = np.arange(3)[::-1]
    ax.barh(y + 0.18, y25, height=0.34, color="#b9b2a0", label="2025")
    ax.barh(y - 0.18, y30, height=0.34, color=INK, label="2030")
    fam = style(ax, lang)
    ax.set_yticks(y)
    ax.set_yticklabels(regions, fontfamily=fam)
    for yy, a, b in zip(y, y25, y30):
        ax.text(a + 12, yy + 0.18, "%d" % a, va="center", fontsize=9, color=MUTE, family=fam)
        ax.text(b + 12, yy - 0.18, "%d" % b, va="center", fontsize=10, color=INK, family=fam, weight="bold")
    ax.set_xlim(0, 1100)
    ax.set_xticks([])
    leg = ax.legend(frameon=False, loc="lower right", prop={"family": fam, "size": 10})
    fig.tight_layout()
    fig.savefig(path, facecolor=PAPER)
    plt.close(fig)


CHIPS = [("TSMC", "台积电", -5.31), ("ASE Technology", "日月光投控", -6.39), ("Foxconn", "鸿海", -4.04),
         ("MediaTek", "联发科", -3.25), ("SK Hynix", "SK海力士", -3.65), ("Advantest", "爱德万", -3.62),
         ("SoftBank Group", "软银集团", -2.75), ("Samsung Electronics", "三星电子", -2.70), ("Tokyo Electron", "东京电子", -1.54)]
MKTS = [("S&P 500", "标普500", -1.02), ("Nasdaq", "纳斯达克", -1.49), ("Dow", "道琼斯", -0.67), ("Russell 2000", "罗素2000", -1.70),
        ("Hang Seng", "恒生指数", 0.40), ("HSCEI", "国企指数", 0.50), ("ChiNext", "创业板指", -2.30), ("STAR 50", "科创50", -2.40),
        ("Nikkei 225", "日经225", -1.41), ("Kospi", "韩国综指", -2.17)]

HEADS = {"brief": "The Day in Brief", "markets": "Markets in Thirty Seconds", "s0": "AI and Chips", "s1": "Hong Kong and China",
         "s2": "Data Centres and Power", "sg": "Tomorrow in Singapore", "watch": "What to Watch", "hint": "Hint of the Day",
         "jargon": "Jargon Buster"}


def pictures():
    plate("The Cassandra", os.path.join(IMG, "masthead.png"), 150, 190, pad=6)
    for k, t in HEADS.items():
        head_plate(t, os.path.join(IMG, "h_%s.png" % k))
    for lang in ("en", "zh"):
        i = 0 if lang == "en" else 1
        hbar([(c[i], c[2]) for c in CHIPS], os.path.join(IMG, "chips_%s.png" % lang), lang,
             "Taipei: Mon 7 Dec close. Tokyo, Seoul: Tue 8 Dec open." if lang == "en" else "台北：12月7日周一收盘；东京、首尔：12月8日周二开盘")
        hbar([(m[i], m[2]) for m in MKTS], os.path.join(IMG, "markets_%s.png" % lang), lang,
             "US and Greater China: Mon 7 Dec close. Japan, Korea: Tue 8 Dec open." if lang == "en" else "美股与大中华区：12月7日周一收盘；日韩：12月8日周二开盘")
        power(os.path.join(IMG, "power_%s.png" % lang), lang)
    hbar([("%s  %s" % (c[0], c[1]), c[2]) for c in CHIPS], os.path.join(IMG, "chips_bi.png"), "zh", "")
    power(os.path.join(IMG, "power_bi.png"), "bi")


# ---------- shared bits ----------
SERIF = "Georgia,Times New Roman,serif"
SANS = "Arial,Helvetica,sans-serif"
ZHF = "Songti SC,Noto Serif SC,Noto Serif CJK SC,SimSun,serif"


def srcline(src, lang, linked_first=False):
    lab = "Source" if lang == "en" else "来源"
    links = " · ".join(esc(n) if (i == 0 and linked_first) else "<a href='%s' style='color:%s;'>%s</a>" % (esc(u), MUTE, esc(n)) for i, (n, u) in enumerate(src))
    return "<div style='font-family:%s;font-size:12px;color:%s;margin-top:6px;'>%s: %s</div>" % (SANS, MUTE, lab, links)


def why(text, lang):
    lab = "Why it matters" if lang == "en" else "为何重要"
    return ("<p style='margin:8px 0 0;font-size:16px;line-height:1.55;'><span style='font-family:%s;font-size:11px;"
            "letter-spacing:.08em;text-transform:uppercase;color:%s;'>%s</span> %s</p>" % (SANS, MUTE, lab, esc(text)))


class Ctx:
    """How a picture is referenced: cid for email, file path for web."""
    def __init__(self, mode):
        self.mode, self.cids = mode, []

    def src(self, name):
        if self.mode == "web":
            return "img/%s" % name
        if name not in self.cids:
            self.cids.append(name)
        return "cid:att%d" % self.cids.index(name)


def heading(ctx, key, lang, text):
    if lang == "en":
        return ("<div style='border-top:2px solid %s;border-bottom:1px solid %s;padding:6px 0 4px;margin:0 0 12px;'>"
                "<img src='%s' alt='%s' height='34' style='height:34px;width:auto;display:block;border:0;'></div>"
                % (INK, INK, ctx.src("h_%s.png" % key), esc(text)))
    return ("<div style='border-top:2px solid %s;border-bottom:1px solid %s;padding:6px 0 4px;margin:0 0 12px;"
            "font-family:%s;font-size:22px;font-weight:700;letter-spacing:.12em;color:%s;'>%s</div>" % (INK, INK, ZHF, INK, esc(text)))


def boxhead(ctx, key, lang, text):
    if ctx.mode == "email":
        return ("<div style='font-family:%s;font-size:12px;letter-spacing:.14em;text-transform:uppercase;font-weight:700;color:%s;"
                "border-bottom:1px solid %s;padding:0 0 4px;margin:0 0 10px;'>%s</div>" % (SANS, DOWN, RULE, esc(text)))
    return heading(ctx, key, lang, text)


def row(inner, pad="18px 24px", border=True):
    b = "border-bottom:1px solid %s;" % RULE if border else ""
    return "<tr><td class='px' style='padding:%s;%s'>%s</td></tr>" % (pad, b, inner)


def figure(ctx, name, cap, alt):
    return ("<img src='%s' alt='%s' width='552' style='width:100%%;max-width:552px;height:auto;display:block;border:0;margin:6px 0 4px;'>"
            "<div style='font-family:%s;font-size:12px;font-style:italic;color:%s;'>%s</div>" % (ctx.src(name), esc(alt), SANS, MUTE, esc(cap)))


def body_font(lang):
    return ZHF if lang == "zh" else SERIF


def edition(ctx, lang):
    L = lambda k: E[k + "_" + lang]
    f = body_font(lang)
    out = []
    out.append(row("<p style='margin:0;font-family:%s;font-size:18px;line-height:1.55;font-style:%s;'>%s</p>"
                   % (f, "italic" if lang == "en" else "normal", esc(L("greet")))))
    items = "".join("<tr><td valign='top' style='font-family:%s;font-size:22px;font-weight:700;padding:0 12px 10px 0;line-height:1.2;'>%d</td>"
                    "<td style='font-family:%s;font-size:16px;line-height:1.55;padding:0 0 10px;'>%s</td></tr>"
                    % (SERIF, i + 1, f, esc(t)) for i, t in enumerate(L("brief")))
    out.append(row(heading(ctx, "brief", lang, "今日要点" if lang == "zh" else HEADS["brief"]) +
                   "<table role='presentation' cellpadding='0' cellspacing='0' width='100%%'>%s</table>" % items))
    # lead
    ld = E["lead"]
    lead = ("<div style='font-family:%s;font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:%s;'>%s</div>"
            "<a href='%s' style='display:block;font-family:%s;font-size:30px;line-height:1.12;font-weight:700;color:%s;text-decoration:none;margin:6px 0 10px;' class='lead'>%s</a>"
            % (SANS, DOWN, esc(ld["kicker_" + lang]), esc(ld["src"][0][1]), f, INK, esc(ld["h_" + lang])))
    lead += figure(ctx, ("chips_bi.png" if ctx.mode == "email" else "chips_%s.png" % lang), ld["cap_" + lang], ld["h_" + lang])
    lead += "".join("<p style='margin:12px 0 0;font-family:%s;font-size:17px;line-height:1.6;'>%s</p>" % (f, esc(p)) for p in ld["p_" + lang])
    lead += why(ld["why_" + lang], lang) + srcline(ld["src"], lang, True)
    out.append(row(lead))
    # markets
    m = E["markets"]
    i = 0 if lang == "en" else 1
    trs = "".join("<tr><td style='padding:6px 0;border-bottom:1px solid %s;font-family:%s;font-size:15px;'>%s</td>"
                  "<td align='right' style='padding:6px 0;border-bottom:1px solid %s;font-family:%s;font-size:15px;'>%s</td>"
                  "<td align='right' style='padding:6px 0 6px 12px;border-bottom:1px solid %s;font-family:%s;font-size:15px;font-weight:700;color:%s;white-space:nowrap;'>%s</td>"
                  "<td align='right' style='padding:6px 0 6px 12px;border-bottom:1px solid %s;font-family:%s;font-size:12px;color:%s;white-space:nowrap;'>%s</td></tr>"
                  % (RULE, f, esc(r[i]), RULE, SERIF, esc(r[2]) or "&nbsp;", RULE, SERIF, UP if r[3].startswith("+") else DOWN,
                     esc(r[3].replace("-", "−")), RULE, SANS, MUTE, esc(r[4] if lang == "en" else r[5])) for r in m["rows"])
    mk = heading(ctx, "markets", lang, m["h_" + lang])
    mk += "<table role='presentation' cellpadding='0' cellspacing='0' width='100%%'>%s</table>" % trs
    if ctx.mode != "email": mk += figure(ctx, "markets_%s.png" % lang, "Daily change. US and Greater China at Monday's close; Japan and Korea at Tuesday's open." if lang == "en" else "单日涨跌幅。美股与大中华区为周一收盘，日韩为周二开盘。", m["h_" + lang])
    mk += "<p style='margin:10px 0 0;font-family:%s;font-size:16px;line-height:1.55;'>%s</p>" % (f, esc(m["note_" + lang]))
    mk += srcline(m["src"], lang)
    out.append(row(mk))
    # sections
    for n, s in enumerate(E["sections"]):
        inner = heading(ctx, "s%d" % n, lang, s["h_" + lang])
        if s.get("img"):
            inner += figure(ctx, ("%s_bi.png" % s["img"]) if ctx.mode == "email" else "%s_%s.png" % (s["img"], lang), s["cap_" + lang], s["h_" + lang])
        for k, st in enumerate(s["stories"]):
            sep = "border-top:1px solid %s;padding-top:14px;" % RULE if k else ""
            inner += ("<div style='margin:14px 0 0;%s'><a href='%s' style='font-family:%s;font-size:20px;line-height:1.25;font-weight:700;color:%s;text-decoration:none;'>%s</a>"
                      "<p style='margin:6px 0 0;font-family:%s;font-size:16px;line-height:1.6;'>%s</p>%s%s</div>"
                      % (sep, esc(st["src"][0][1]), f, INK, esc(st["h_" + lang]), f, esc(st["b_" + lang]), why(st["why_" + lang], lang), srcline(st["src"], lang, True)))
        out.append(row(inner))
    # Singapore
    sg = E["sg"]
    trs = "".join("<tr><td valign='top' style='font-family:%s;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:%s;padding:4px 14px 10px 0;white-space:nowrap;'>%s</td>"
                  "<td style='font-family:%s;font-size:16px;line-height:1.5;padding:2px 0 10px;'>%s</td></tr>"
                  % (SANS, MUTE, esc(a), f, esc(b)) for a, b in sg["items_" + lang])
    out.append(row(heading(ctx, "sg", lang, sg["h_" + lang]) + "<table role='presentation' cellpadding='0' cellspacing='0' width='100%%'>%s</table>" % trs + srcline(sg["src"], lang)))
    # watch + hint side by side on desktop
    wl = "".join("<li style='margin:0 0 8px;'>%s</li>" % esc(t) for t in L("watch"))
    watch = heading(ctx, "watch", lang, "关注焦点" if lang == "zh" else HEADS["watch"]) + \
        "<ul style='margin:0;padding-left:18px;font-family:%s;font-size:16px;line-height:1.5;'>%s</ul>" % (f, wl)
    hint = boxhead(ctx, "hint", lang, "今日提示" if lang == "zh" else HEADS["hint"]) + \
        "<p style='margin:0;font-family:%s;font-size:16px;line-height:1.6;'>%s</p>" % (f, esc(L("hint")))
    out.append("<tr><td style='border-bottom:1px solid %s;padding:0;'><table role='presentation' width='100%%' cellpadding='0' cellspacing='0'><tr>"
               "<td class='col' width='50%%' valign='top' style='width:50%%;padding:18px 14px 18px 24px;border-right:1px solid %s;'>%s</td>"
               "<td class='col' width='50%%' valign='top' style='width:50%%;padding:18px 24px 18px 14px;'>%s</td></tr></table></td></tr>" % (RULE, RULE, watch, hint))
    jl = "".join("<p style='margin:0 0 8px;font-family:%s;font-size:15px;line-height:1.5;'><b>%s</b> · %s</p>" % (f, esc(a), esc(b)) for a, b in L("jargon"))
    out.append(row(boxhead(ctx, "jargon", lang, "术语小辞典" if lang == "zh" else HEADS["jargon"]) + jl))
    out.append(row("<p style='margin:0;text-align:center;font-family:%s;font-size:16px;font-style:italic;color:%s;'>%s</p>" % (f, MUTE, esc(L("aside")))))
    return "".join(out)


def dateline(lang):
    L = lambda k: E[k + "_" + lang]
    parts = [L("date"), L("edition"), L("place"), L("weather")]
    return ("<div style='font-family:%s;font-size:12px;letter-spacing:.05em;color:%s;text-align:center;border-top:1px solid %s;"
            "border-bottom:3px double %s;padding:6px 0;'>%s</div>" % (SANS, INK, INK, INK, " &nbsp;|&nbsp; ".join(esc(p) for p in parts)))


# ---------- email ----------
def email(web_url):
    ctx = Ctx("email")
    mast = ("<img src='%s' alt='The Cassandra' width='552' style='width:100%%;max-width:552px;height:auto;display:block;border:0;margin:0 auto;'>" % ctx.src("masthead.png"))
    langbar = ("<div style='font-family:%s;font-size:13px;text-align:center;padding:10px 0 0;'>"
               "<b>English</b> &nbsp;·&nbsp; <a href='#zh' style='color:%s;'>中文版在下方 ↓</a>"
               "%s</div>" % (SANS, INK, (" &nbsp;·&nbsp; <a href='%s' style='color:%s;'>网页版一键切换 / Web edition</a>" % (esc(web_url), INK)) if web_url else ""))
    en = edition(ctx, "en")
    zh_banner = ("<tr><td style='padding:22px 24px 0;'><a name='zh' id='zh'></a>"
                 "<div style='border-top:3px double %s;border-bottom:1px solid %s;padding:8px 0;text-align:center;font-family:%s;font-size:26px;font-weight:700;letter-spacing:.3em;'>中文版</div>"
                 "%s</td></tr>" % (INK, INK, ZHF, dateline("zh")))
    zh = edition(ctx, "zh")
    foot = ("<tr><td style='padding:16px 24px 22px;border-top:3px double %s;font-family:%s;font-size:12px;line-height:1.6;color:%s;'>%s<br>%s</td></tr>"
            % (INK, SANS, MUTE, esc(E["foot_en"]), esc(E["foot_zh"])))
    pre = esc(E["brief_en"][0])
    doc = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           "<meta name='color-scheme' content='light only'><meta name='supported-color-schemes' content='light'>"
           "<title>The Cassandra</title><style>@media only screen and (max-width:620px){.col{display:block!important;width:100%%!important;"
           "border-right:0!important;padding:16px 18px!important;box-sizing:border-box;}.px{padding:16px 18px!important;}.lead{font-size:26px!important;}}</style></head>"
           "<body style='margin:0;padding:0;background:#ebe7dc;'><div style='display:none;max-height:0;overflow:hidden;'>%s</div>"
           "<table role='presentation' width='100%%' cellpadding='0' cellspacing='0' style='background:#ebe7dc;'><tr><td align='center' style='padding:16px 8px;'>"
           "<table role='presentation' width='600' cellpadding='0' cellspacing='0' style='width:100%%;max-width:600px;background:%s;color:%s;border:1px solid %s;'>"
           "<tr><td style='padding:18px 24px 0;'>%s%s%s</td></tr>%s%s%s%s</table></td></tr></table></body></html>"
           % (pre, PAPER, INK, RULE, mast, dateline("en"), langbar, en, zh_banner, zh, foot))
    return doc, ctx.cids


# ---------- web ----------
def web():
    cw, cz = Ctx("web"), Ctx("web")
    en, zh = edition(cw, "en"), edition(cz, "zh")
    head = ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>The Cassandra · 8 Dec 2026</title>"
            "<meta name=\"claude:search\" content=\"An old-style newspaper edition of daily market and AI news for Singapore readers, with a gothic masthead, charts and a switch between English and Chinese. Readers scroll one page of short stories with source links.\">"
            "<link href='https://fonts.googleapis.com/css2?family=UnifrakturMaguntia&family=Old+Standard+TT:ital,wght@0,400;0,700;1,400&family=Noto+Serif+SC:wght@400;700&display=swap' rel='stylesheet'>"
            "<style>/* VOICE calm broadsheet | IDEA a printed evening paper | PICTURE gothic nameplate and ink charts | COLOUR newsprint, ink, oxblood | TYPE blackletter, Old Standard, Noto Serif SC */"
            ":root{color-scheme:light}body{margin:0;background:#ebe7dc;color:%s}*{box-sizing:border-box;min-width:0}"
            ".wrap{max-width:640px;margin:0 auto;padding:16px 8px 40px}.bar{position:sticky;top:0;z-index:5;display:flex;justify-content:center;gap:0;padding:8px;background:#ebe7dc}"
            ".bar button{font:600 14px Arial,sans-serif;min-height:44px;min-width:110px;padding:0 18px;border:1px solid %s;background:%s;color:%s;cursor:pointer}"
            ".bar button[aria-pressed=true]{background:%s;color:%s}.bar button:focus-visible{outline:3px solid %s;outline-offset:2px}"
            "[data-l]{display:none}body.en [data-l=en],body.zh [data-l=zh]{display:block}"
            "body.en [data-l=en] td,body.en [data-l=en] p,body.en [data-l=en] li,body.en [data-l=en] a{font-family:'Old Standard TT',Georgia,serif}"
            "body.zh [data-l=zh] td,body.zh [data-l=zh] p,body.zh [data-l=zh] li,body.zh [data-l=zh] a,body.zh [data-l=zh] div{font-family:'Noto Serif SC','Songti SC',serif}"
            ".mast{font-family:'UnifrakturMaguntia',serif;font-size:clamp(46px,11vw,76px);line-height:1;text-align:center;margin:6px 0 10px;color:%s}"
            "@media(max-width:620px){.col{display:block!important;width:100%%!important;border-right:0!important;padding:16px 18px!important}.px{padding:16px 18px!important}.lead{font-size:26px!important}}"
            "@media (prefers-reduced-motion:reduce){*{transition:none!important}}</style></head>"
            % (INK, INK, PAPER, INK, INK, PAPER, DOWN, INK))
    def paper(lang, body):
        return ("<div data-l='%s'><table role='presentation' width='100%%' cellpadding='0' cellspacing='0' style='background:%s;border:1px solid %s;'>"
                "<tr><td style='padding:18px 24px 0;'><img src='img/masthead.png' alt='The Cassandra' style='width:100%%;max-width:552px;height:auto;display:block;margin:0 auto;'>%s</td></tr>%s"
                "<tr><td style='padding:16px 24px 22px;border-top:3px double %s;font-family:Arial,sans-serif;font-size:12px;line-height:1.6;color:%s;'>%s</td></tr></table></div>"
                % (lang, PAPER, RULE, dateline(lang), body, INK, MUTE, esc(E["foot_" + lang])))
    bar = ("<div class='bar' role='group' aria-label='Language'><button id='b-en' type='button' aria-pressed='true'>English</button>"
           "<button id='b-zh' type='button' aria-pressed='false'>中文</button></div>")
    script = ("<script>{const b=document.body,e=document.getElementById('b-en'),z=document.getElementById('b-zh');"
              "function set(l){b.className=l;document.documentElement.lang=l==='zh'?'zh-Hans':'en';e.setAttribute('aria-pressed',l==='en');"
              "z.setAttribute('aria-pressed',l==='zh');try{localStorage.setItem('cassandra-lang',l)}catch(x){}}"
              "let s='en';try{s=localStorage.getItem('cassandra-lang')||'en'}catch(x){}if(location.hash==='#zh')s='zh';if(location.hash==='#en')s='en';"
              "set(s==='zh'?'zh':'en');e.addEventListener('click',()=>set('en'));z.addEventListener('click',()=>set('zh'));"
              "addEventListener('hashchange',()=>{if(location.hash==='#zh')set('zh');if(location.hash==='#en')set('en')});}</script>")
    return head + "<body class='en'>" + bar + "<div class='wrap'>" + paper("en", en) + paper("zh", zh) + "</div>" + script + "</body></html>"


if __name__ == "__main__":
    pictures()
    url = sys.argv[1] if len(sys.argv) > 1 else ""
    doc, cids = email(url)
    open(os.path.join(OUT, "email.html"), "w", encoding="utf-8").write(doc)
    json.dump(cids, open(os.path.join(OUT, "email_cids.json"), "w"))
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(web())
    print("email images:", len(cids), cids)
    print("email bytes:", len(doc.encode()))
