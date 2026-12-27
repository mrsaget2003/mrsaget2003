#!/usr/bin/env python3
"""Génère les cartes SVG du profil GitHub (thème sombre + thème clair).

Tout le texte est converti en tracés vectoriels : les cartes s'affichent avec
les polices de la charte (Chillax, Synonym, JetBrains Mono) partout, sans
embarquer de fichier de police dans le SVG.

Prérequis :  pip install fonttools uharfbuzz
Polices    :  placer dans _README/src/fonts/ (dossier ignoré par git) :
              Chillax-Semibold.ttf, Synonym-Regular.ttf, Synonym-Semibold.ttf
              (fontshare.com) et JetBrainsMono-Regular.ttf, JetBrainsMono-Medium.ttf
Lancer     :  python _README/src/build.py   ->   _README/svg/*.svg
"""
import base64
import html
import pathlib
import re

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

SRC = pathlib.Path(__file__).resolve().parent
IMG, FONTS, OUT = SRC / "img", SRC / "fonts", SRC.parent / "svg"
W = 1000  # largeur de toutes les cartes (unités du viewBox)

# --- Charte mrsaget2003 -------------------------------------------------------
CREAM, STONE, CHARCOAL, OBSIDIAN, NIGHT = "#FFFCF2", "#CCC5B9", "#403D39", "#252422", "#1A1917"
THEMES = {
    "dark": dict(bg=OBSIDIAN, border=CHARCOAL, text=CREAM, sub=STONE, muted="#958E83",
                 chip="#2E2B28", chipb=CHARCOAL, chipt=STONE, hair="#36332F", dot=CREAM),
    "light": dict(bg=CREAM, border=STONE, text=OBSIDIAN, sub=CHARCOAL, muted="#736D64",
                  chip="#F4EFE4", chipb=STONE, chipt=CHARCOAL, hair="#E4DED2", dot=OBSIDIAN),
}

# --- Texte -> tracés -------------------------------------------------------------
class Font:
    def __init__(self, key, file):
        path = FONTS / file
        self.key = key
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.upem = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self.paths = {}

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text.replace("\u00a0", " ").replace("\u202f", " "))
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        return [(i.codepoint, p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def path(self, gid):
        if gid not in self.paths:
            pen = SVGPathPen(self.gs, ntos=lambda v: "%d" % round(v))
            self.gs[self.tt.getGlyphName(gid)].draw(pen)
            self.paths[gid] = pen.getCommands()
        return self.paths[gid]

    def width(self, text, size, ls=0.0):
        g = self.shape(text)
        return sum(a for _, a, _, _ in g) * size / self.upem + ls * max(len(g) - 1, 0)

    def cumulative(self, text, size):
        out, x = [0.0], 0.0
        for _, a, _, _ in self.shape(text):
            x += a * size / self.upem
            out.append(x)
        return out


CHILLAX = Font("c", "Chillax-Semibold.ttf")
SYN = Font("r", "Synonym-Regular.ttf")
SYN_B = Font("s", "Synonym-Semibold.ttf")
MONO = Font("m", "JetBrainsMono-Regular.ttf")
MONO_M = Font("n", "JetBrainsMono-Medium.ttf")


def esc(s):
    return html.escape(s, quote=True)


def data_uri(name):
    mime = "image/png" if name.endswith(".png") else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode((IMG / name).read_bytes()).decode()


class Svg:
    def __init__(self, h, title, desc=""):
        self.h, self.title, self.desc = h, title, desc
        self.glyphs, self.defs, self.body, self.css = {}, [], [], []
        self._id = 0

    def uid(self, prefix):
        self._id += 1
        return f"{prefix}{self._id}"

    def add(self, *parts):
        self.body.extend(parts)

    def uses(self, font, text, size, ls=0.0):
        s = size / font.upem
        x, parts = 0.0, []
        for gid, adv, xo, yo in font.shape(text):
            d = font.path(gid)
            if d:
                key = f"{font.key}{gid}"
                self.glyphs[key] = d
                attrs = f' x="{x + xo:.0f}"' if round(x + xo) else ""
                attrs += f' y="{yo:.0f}"' if yo else ""
                parts.append(f'<use href="#{key}"{attrs}/>')
            x += adv + ls / s
        return "".join(parts), x * s - (ls if text else 0)

    def text(self, txt, x, y, font, size, fill, anchor="start", ls=0.0, cls=None, opacity=None):
        parts, w = self.uses(font, txt, size, ls)
        if anchor == "end":
            x -= w
        elif anchor == "middle":
            x -= w / 2
        s = size / font.upem
        extra = f' class="{cls}"' if cls else ""
        extra += f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<g transform="translate({x:.1f} {y:.1f}) scale({s:.5f} {-s:.5f})" fill="{fill}"{extra}>{parts}</g>')
        return w

    def image(self, name, x, y, w, h, rx=0, circle=False, aspect="xMidYMid slice"):
        clip = ""
        if rx or circle:
            cid = self.uid("k")
            shape = (f'<circle cx="{x + w / 2}" cy="{y + h / 2}" r="{w / 2}"/>' if circle
                     else f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')
            self.defs.append(f'<clipPath id="{cid}">{shape}</clipPath>')
            clip = f' clip-path="url(#{cid})"'
        self.add(f'<image href="{data_uri(name)}" x="{x}" y="{y}" width="{w}" height="{h}" '
                 f'preserveAspectRatio="{aspect}"{clip}/>')

    def render(self):
        glyphs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.glyphs.items())
        css = "".join(self.css) + "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
        desc = f"<desc>{esc(self.desc)}</desc>" if self.desc else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{self.h}" '
                f'viewBox="0 0 {W} {self.h}" role="img" aria-labelledby="t">'
                f'<title id="t">{esc(self.title)}</title>{desc}<style>{css}</style>'
                f'<defs>{glyphs}{"".join(self.defs)}</defs>{"".join(self.body)}</svg>')


# --- Mise en page ------------------------------------------------------------------
def rich(svg, text, x, y, maxw, size, lh, color, strong_color, font=SYN, strong=SYN_B):
    """Paragraphe avec **mots forts**. Renvoie la ligne de base de la dernière ligne."""
    tokens, space = [], True
    for i, chunk in enumerate(text.split("**")):
        for j, word in enumerate(chunk.split(" ")):
            if j:
                space = True
            if word:
                tokens.append((word, i % 2 == 1, space))
                space = False
    lines, cur, cx = [], [], 0.0
    for word, st, sp in tokens:
        f = strong if st else font
        w = f.width(word, size)
        gap = font.width(" ", size) if (sp and cur) else 0
        if cur and cx + gap + w > maxw:
            lines.append(cur)
            cur, cx, gap = [], 0.0, 0
        cur.append((word, st, sp and bool(cur)))
        cx += gap + w
    if cur:
        lines.append(cur)
    for n, line in enumerate(lines):
        runs = []
        for word, st, sp in line:
            if runs and runs[-1][1] == st:
                runs[-1][0] += (" " if sp else "") + word
            else:
                runs.append([(" " if sp else "") + word, st])
        cx = x
        for txt, st in runs:
            f = strong if st else font
            cx += svg.text(txt, cx, y + n * lh, f, size, strong_color if st else color)
    return y + (len(lines) - 1) * lh


def chips(svg, T, items, x, y, maxw, size=12.5, h=28):
    cx, cy = x, y
    for item in items:
        w = MONO.width(item, size) + 24
        if cx > x and cx + w > x + maxw:
            cx, cy = x, cy + h + 8
        svg.add(f'<rect x="{cx}" y="{cy}" width="{w:.1f}" height="{h}" rx="6" fill="{T["chip"]}" '
                f'stroke="{T["chipb"]}"/>')
        svg.text(item, cx + 12, cy + h / 2 + size * 0.36, MONO, size, T["chipt"])
        cx += w + 8
    return cy + h


def frame(svg, T):
    svg.body.insert(0, f'<rect x=".5" y=".5" width="{W - 1}" height="{svg.h - 1}" rx="12" '
                       f'fill="{T["bg"]}" stroke="{T["border"]}"/>')


def heading(svg, T, title, comment):
    svg.text(title, 40, 66, CHILLAX, 30, T["text"])
    svg.text(comment, W - 40, 62, MONO, 13, T["muted"], anchor="end")


def hair(svg, T, x1, x2, y):
    svg.add(f'<path d="M{x1} {y}H{x2}" stroke="{T["hair"]}"/>')


# Monogramme mrsaget2003 (viewBox 1024), barres remises dans l'ordre gauche -> droite
_LOGO_SRC = (SRC.parent / "logo" / "logo-1-transparent.svg").read_text(encoding="utf-8")
LOGO = [re.findall(r'd="([^"]+)"', _LOGO_SRC)[i] for i in (3, 2, 0, 1)]


# --- Cartes ----------------------------------------------------------------------------
def header(T):
    svg = Svg(532, "Marc-Karlin Saget — Développeur web assisté par IA, designer d’identité de marque, "
                   "fondateur & CTO de Prelakay",
              "Profil : étudiant en informatique aux Cayes (Haïti), disponible pour freelance et stage.")
    cover_h, cx, cy = 260, 140, 262
    card = svg.uid("card")
    svg.defs.append(f'<clipPath id="{card}"><rect width="{W}" height="{svg.h}" rx="12"/></clipPath>')
    svg.defs.append(
        '<pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">'
        f'<path d="M32 0H0V32" fill="none" stroke="{CREAM}" stroke-opacity=".06"/></pattern>'
        '<linearGradient id="fade" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity=".15"/>'
        '<stop offset="1" stop-color="#fff"/></linearGradient>'
        '<mask id="gridmask"><rect width="1000" height="260" fill="url(#fade)"/></mask>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{STONE}" stop-opacity=".22"/>'
        f'<stop offset="1" stop-color="{STONE}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="sheen" x1="0" x2="1"><stop offset="0" stop-color="{CREAM}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{CREAM}" stop-opacity=".07"/>'
        f'<stop offset="1" stop-color="{CREAM}" stop-opacity="0"/></linearGradient>')
    svg.css.append(
        ".bar{transform-box:fill-box;transform-origin:50% 100%;animation:rise 1.2s cubic-bezier(.2,.8,.2,1) both}"
        ".b1{animation-delay:.15s}.b2{animation-delay:.3s}.b3{animation-delay:.45s}.b4{animation-delay:.6s}"
        "@keyframes rise{from{opacity:0;transform:translateY(160px)}to{opacity:1;transform:none}}"
        ".glow{animation:drift 16s ease-in-out infinite alternate}"
        "@keyframes drift{from{transform:translateX(-90px)}to{transform:translateX(90px)}}"
        ".sheen{animation:sheen 9s ease-in-out infinite}"
        "@keyframes sheen{0%{transform:translateX(-500px)}55%,100%{transform:translateX(1500px)}}"
        f".ring{{transform-origin:{cx}px {cy}px;animation:spin 60s linear infinite}}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        ".blink{animation:blink 1s steps(1) infinite}@keyframes blink{50%{opacity:0}}"
        ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}"
        "@keyframes pulse{from{transform:scale(1);opacity:.55}to{transform:scale(3.2);opacity:0}}")

    # Couverture (identique dans les deux thèmes, comme une photo de couverture)
    svg.add(f'<g clip-path="url(#{card})"><rect width="{W}" height="{cover_h}" fill="{NIGHT}"/>'
            f'<rect width="{W}" height="{cover_h}" fill="url(#grid)" mask="url(#gridmask)"/>'
            f'<ellipse class="glow" cx="770" cy="120" rx="300" ry="190" fill="url(#glow)"/>'
            f'<rect class="sheen" x="0" y="0" width="260" height="{cover_h}" fill="url(#sheen)" '
            f'transform="skewX(-18)"/>')
    bars = "".join(f'<path class="bar b{i + 1}" d="{d}"/>' for i, d in enumerate(LOGO))
    svg.add(f'<g transform="translate(688 -12) scale(.27)" fill="{CREAM}">{bars}</g>')
    w = svg.text("MRSAGET2003", 40, 48, MONO_M, 12, CREAM, ls=3, opacity=.8)
    svg.add(f'<path d="M{40 + w + 14} 43.5h56" stroke="{STONE}" stroke-opacity=".45"/>')
    svg.text("PORTFOLIO", 40 + w + 84, 48, MONO_M, 12, STONE, ls=3, opacity=.7)
    svg.text("18.19°N · 73.75°W", W - 40, 240, MONO, 11.5, STONE, anchor="end", ls=1, opacity=.55)

    # Terminal : les rôles se tapent et s'effacent en boucle (SMIL)
    x0, y0, size = 300, 168, 22
    svg.text("~/les-cayes $ whoami", x0, y0 - 42, MONO, 14, STONE, opacity=.6)
    roles = ["Développeur web assisté par IA", "Designer d’identité de marque", "Fondateur & CTO @Prelakay",
             "Vibecoder — Claude Code", "Étudiant en informatique"]
    period, slot = 15.0, 3.0
    for i, role in enumerate(roles):
        cum = MONO.cumulative(role, size)
        n = len(cum) - 1
        times, vals = [], []
        for k in range(n + 1):
            times.append(k * 1.3 / n); vals.append(cum[k])
        for k in range(n, -1, -1):
            times.append(2.55 + (n - k) * 0.3 / n); vals.append(cum[k])
        times.append(slot); vals.append(0)
        kt = ";".join(f"{t / period:.4f}" for t in times) + ";1"
        vw = ";".join(f"{v:.1f}" for v in vals) + ";0"
        vx = ";".join(f"{x0 + v + 2:.1f}" for v in vals) + f";{x0}"
        anim = (f'dur="{period}s" begin="{i * slot}s" repeatCount="indefinite" calcMode="discrete" '
                f'keyTimes="{kt}"')
        cid = svg.uid("type")
        # Sans animation (rendu statique), seul le premier rôle reste affiché en entier
        base_w, base_op = (cum[-1], 1) if i == 0 else (0, 0)
        svg.defs.append(f'<clipPath id="{cid}"><rect x="{x0}" y="{y0 - 26}" height="36" width="{base_w:.1f}">'
                        f'<animate attributeName="width" values="{vw}" {anim}/></rect></clipPath>')
        parts, _ = svg.uses(MONO, role, size)
        s = size / MONO.upem
        svg.add(f'<g clip-path="url(#{cid})"><g transform="translate({x0} {y0}) scale({s:.5f} {-s:.5f})" '
                f'fill="{CREAM}">{parts}</g></g>')
        svg.add(f'<g opacity="{base_op}"><animate attributeName="opacity" values="1;0" keyTimes="0;{slot / period:.4f}" '
                f'dur="{period}s" begin="{i * slot}s" repeatCount="indefinite" calcMode="discrete"/>'
                f'<rect class="blink" x="{x0 + base_w + 2:.1f}" y="{y0 - 19}" width="11" height="24" fill="{STONE}">'
                f'<animate attributeName="x" values="{vx}" {anim}/></rect></g>')
    svg.add("</g>")

    # Photo de profil + anneau « disponible » qui tourne
    svg.add(f'<circle cx="{cx}" cy="{cy}" r="101" fill="{T["bg"]}"/>',
            f'<circle cx="{cx}" cy="{cy}" r="95" fill="{STONE}"/>')
    ring = "DISPONIBLE • FREELANCE & STAGE • OPEN TO WORK • "
    step, size, ring_parts = 360 / len(ring), 11, []
    for k, ch in enumerate(ring):
        if ch == " ":
            continue
        parts, gw = svg.uses(MONO_M, ch, size)
        s = size / MONO_M.upem
        ring_parts.append(f'<g transform="rotate({k * step:.2f} {cx} {cy}) translate({cx - gw / 2:.2f} {cy - 81.5}) '
                          f'scale({s:.5f} {-s:.5f})">{parts}</g>')
    svg.add(f'<g class="ring" fill="{OBSIDIAN}">{"".join(ring_parts)}</g>')
    svg.add(f'<circle cx="{cx}" cy="{cy}" r="77" fill="{CHARCOAL}"/>')
    svg.image("avatar.png", cx - 77, cy - 77, 154, 154, circle=True, aspect="xMidYMin slice")

    # Identité
    svg.text("Marc-Karlin Saget", 272, 320, CHILLAX, 40, T["text"])
    last = rich(svg, "Développeur web assisté par IA · Designer d’identité de marque · "
                     "**Fondateur & CTO @Prelakay**", 272, 354, 400, 17, 24, T["sub"], T["text"])
    y = last + 32
    w = svg.text("Les Cayes, Haïti · Remote · ", 272, y, SYN, 15, T["muted"])
    svg.text("mrsaget2003.netlify.app", 272 + w, y, SYN_B, 15, T["text"])

    # Colonne entreprise / formation (comme sur LinkedIn)
    svg.image("prelakay.jpg", 700, 290, 42, 42, rx=8)
    svg.text("Prelakay", 756, 316, SYN_B, 16, T["text"])
    svg.add(f'<rect x="700" y="348" width="42" height="42" rx="8" fill="{CREAM}" stroke="{T["border"]}"/>')
    svg.image("bti.png", 704, 352, 34, 34, aspect="xMidYMid meet")
    svg.text("Université Épiscopale", 756, 365, SYN_B, 16, T["text"])
    svg.text("d’Haïti — BTI", 756, 386, SYN_B, 16, T["text"])

    # Encadré « Disponible pour travailler »
    svg.add(f'<rect x="40" y="436" width="920" height="64" rx="10" fill="{T["chip"]}" stroke="{T["border"]}"/>',
            f'<circle class="pulse" cx="66" cy="468" r="5" fill="{T["dot"]}"/>',
            f'<circle cx="66" cy="468" r="5" fill="{T["dot"]}"/>')
    svg.text("Disponible pour travailler", 86, 463, SYN_B, 16, T["text"])
    svg.text("Freelance & stage — sites web, identités de marque et produits assistés par IA", 86, 485,
             SYN, 14, T["sub"])
    svg.text("HT · FR · EN", 936, 473, MONO, 12.5, T["muted"], anchor="end", ls=1)
    frame(svg, T)
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{svg.h - 1}" rx="12" fill="none" stroke="{T["border"]}"/>')
    return svg


def about(T):
    svg = Svg(0, "Infos — à propos de Marc-Karlin Saget")
    heading(svg, T, "Infos", "// à propos")
    paras = [
        "Je suis **étudiant en sciences informatiques** et je livre de vrais produits. Ma force\u00a0? "
        "Je construis avec **Claude Code** au quotidien — j’ai fait du développement assisté par l’IA "
        "(le fameux vibecoding) un vrai savoir-faire\u00a0: je cadre le besoin, je pilote l’IA, je relis "
        "chaque ligne et je livre des **sites rapides, propres et prêts pour la production.**",
        "Le code n’est que la moitié de l’histoire. Je suis aussi **designer d’identité de marque**\u00a0: "
        "logos, palettes, typographies et chartes graphiques qui rendent une marque reconnaissable au "
        "premier regard. Design et développement dans les mêmes mains, c’est un produit **beau et qui fonctionne.**",
        "Aujourd’hui, je suis **fondateur et CTO de Prelakay**, la marketplace haïtienne qui met en ligne "
        "les commerces locaux, tout en terminant ma licence. Avant cela, j’ai dirigé la partie technique "
        "de Grandou Agency. Un site, une marque ou une idée un peu folle\u00a0? **Construisons-la ensemble\u00a0!**",
    ]
    y = 112
    for p in paras:
        y = rich(svg, p, 40, y, 920, 16.5, 27, T["sub"], T["text"]) + 42
    top = y - 14
    svg.add(f'<rect x="40" y="{top}" width="920" height="76" rx="10" fill="none" stroke="{T["border"]}"/>',
            f'<rect x="64" y="{top + 21}" width="11" height="11" transform="rotate(45 69.5 {top + 26.5})" '
            f'fill="none" stroke="{T["text"]}" stroke-width="1.6"/>')
    svg.text("Principales compétences", 92, top + 32, SYN_B, 16, T["text"])
    svg.text("Claude Code · Identité de marque · React · TypeScript · Supabase · SEO", 92, top + 56,
             SYN, 15, T["sub"])
    svg.h = top + 76 + 36
    frame(svg, T)
    return svg


def featured(T):
    svg = Svg(700, "Sélection — Prelakay (site et application), ht-i18n, plateforme Grandou")
    heading(svg, T, "Sélection", "// projets phares")
    tiles = [
        ("prelakay-site", "Prelakay — Site officiel",
         "Le site trilingue (FR · EN · Kreyòl) de la marketplace haïtienne qui met en ligne les commerces locaux.",
         "prelakay.com ↗"),
        ("prelakay-app", "Prelakay — Application web",
         "Trouver un produit près de chez soi, payer avec PrelakayPay ou MonCash, retirer avec un QR code.",
         "app.prelakay.com ↗"),
        ("ht-i18n", "ht-i18n — Librairie npm open source",
         "La première librairie i18n avec support natif du kreyòl ayisyen. Écrite en TypeScript.",
         "github.com/mrsaget2003/ht-i18n ↗"),
        ("grandou", "Plateforme Grandou Agency",
         "Dashboard multi-rôles pour piloter la digitalisation, le branding et le web des clients de l’agence.",
         "grandouagency.com ↗"),
    ]
    tw, th, media = 450, 272, 150
    for i, (kind, title, desc, link) in enumerate(tiles):
        x, y = 40 + (i % 2) * (tw + 20), 98 + (i // 2) * (th + 20)
        clip = svg.uid("t")
        svg.defs.append(f'<clipPath id="{clip}"><rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="10"/></clipPath>')
        svg.add(f'<g clip-path="url(#{clip})"><rect x="{x}" y="{y}" width="{tw}" height="{th}" fill="{T["chip"]}"/>')
        mx, my = x + tw / 2, y + media / 2
        if kind == "prelakay-site":
            svg.add(f'<rect x="{x}" y="{y}" width="{tw}" height="{media}" fill="#0E6B73"/>')
            svg.image("prelakay.jpg", mx - 55, my - 55, 110, 110)
        elif kind == "prelakay-app":
            svg.add(f'<rect x="{x}" y="{y}" width="{tw}" height="{media}" fill="{NIGHT}"/>')
            svg.add(f'<rect x="{mx - 44}" y="{my - 44}" width="88" height="88" rx="22" fill="#0E6B73"/>')
            svg.image("prelakay.jpg", mx - 40, my - 40, 80, 80, rx=18)
            svg.add(f'<circle cx="{mx + 40}" cy="{my - 40}" r="11" fill="{CREAM}" stroke="{NIGHT}" stroke-width="3"/>')
            svg.text("1", mx + 40, my - 36, SYN_B, 12, OBSIDIAN, anchor="middle")
        elif kind == "ht-i18n":
            svg.add(f'<rect x="{x}" y="{y}" width="{tw}" height="{media}" fill="{NIGHT}"/>')
            svg.text("import { t } from 'ht-i18n'", x + 34, y + 58, MONO, 15, STONE, opacity=.65)
            w = svg.text("t('welcome')", x + 34, y + 96, MONO, 18, CREAM)
            svg.text("// → \u201cByenveni !\u201d", x + 46 + w, y + 96, MONO, 15, STONE, opacity=.8)
        else:
            svg.add(f'<rect x="{x}" y="{y}" width="{tw}" height="{media}" fill="#000"/>')
            svg.image("grandou.jpg", mx - 55, my - 55, 110, 110)
        svg.add(f'<path d="M{x} {y + media}h{tw}" stroke="{T["border"]}"/></g>')
        svg.add(f'<rect x="{x + .5}" y="{y + .5}" width="{tw - 1}" height="{th - 1}" rx="10" fill="none" '
                f'stroke="{T["border"]}"/>')
        svg.text(title, x + 20, y + media + 34, SYN_B, 17, T["text"])
        rich(svg, desc, x + 20, y + media + 58, tw - 40, 14, 21, T["sub"], T["text"])
        svg.text(link, x + 20, y + th - 18, MONO, 12.5, T["muted"])
    frame(svg, T)
    return svg


def timeline(T, title, comment, items, alt):
    svg = Svg(0, alt)
    heading(svg, T, title, comment)
    y = 104
    for n, it in enumerate(items):
        if n:
            hair(svg, T, 120, 960, y - 26)
        if it.get("logo_bg"):
            svg.add(f'<rect x="40" y="{y}" width="56" height="56" rx="10" fill="{it["logo_bg"]}" stroke="{T["border"]}"/>')
            svg.image(it["logo"], 46, y + 6, 44, 44, aspect="xMidYMid meet")
        else:
            svg.image(it["logo"], 40, y, 56, 56, rx=10)
        svg.text(it["role"], 120, y + 20, SYN_B, 19, T["text"])
        svg.text(it["org"], 120, y + 44, SYN, 15, T["sub"])
        svg.text(it["meta"], 120, y + 66, SYN, 14, T["muted"])
        yy = y + 102
        if it.get("text"):
            yy = rich(svg, it["text"], 120, yy, 840, 15, 24, T["sub"], T["text"]) + 30
        for b in it.get("bullets", []):
            svg.text("—", 120, yy, SYN, 15, T["muted"])
            yy = rich(svg, b, 144, yy, 816, 15, 24, T["sub"], T["text"]) + 26
        yy = chips(svg, T, it["tags"], 120, yy - 4, 840) if it.get("tags") else yy - 24
        y = yy + 56
    svg.h = y - 26
    frame(svg, T)
    return svg


def experience(T):
    return timeline(T, "Expérience", "// là où je travaille", [
        dict(logo="prelakay.jpg", role="Fondateur & CTO", org="Prelakay · Startup marketplace",
             meta="Les Cayes, Haïti · Poste actuel",
             text="J’ai fondé **Prelakay**, la marketplace haïtienne qui met en ligne les commerces locaux, "
                  "et j’en pilote la technique. J’ai conçu son site officiel — le premier point de contact "
                  "avec les acheteurs, les vendeurs et les livreurs\u00a0:",
             bullets=["Site **trilingue** (français, anglais, kreyòl) avec FAQ et journal d’actualités",
                      "Listes d’attente acheteurs & business reliées à Google Sheets via **Apps Script**",
                      "Optimisation **SEO** (données structurées, Open Graph) et performance",
                      "Google Analytics, Tag Manager & Ads · automatisation de l’email marketing"],
             tags=["HTML5", "CSS3", "JavaScript", "React", "TypeScript", "TailwindCSS", "Apps Script", "Claude Code"]),
        dict(logo="grandou.jpg", role="Chef technique", org="Grandou Agency · Agence digitale",
             meta="Les Cayes, Haïti",
             text="Direction du département technique\u00a0: conception et développement de **sites web clients** "
                  "et de la **plateforme de gestion de l’agence**, de la première maquette jusqu’au déploiement.",
             tags=["HTML5", "CSS3", "JavaScript", "React", "TailwindCSS", "PHP", "Supabase", "Claude Code"]),
    ], "Expérience — Fondateur & CTO de Prelakay ; Chef technique chez Grandou Agency")


def education(T):
    return timeline(T, "Formation", "// licences & certifications", [
        dict(logo="bti.png", logo_bg=CREAM, role="Université Épiscopale d’Haïti — BTI",
             org="Licence en sciences informatiques", meta="Les Cayes, Haïti · En cours",
             text="Architecture des ordinateurs · Algorithmique & programmation · Développement web moderne"),
        dict(logo="freecodecamp.png", role="freeCodeCamp", org="Certification JavaScript",
             meta="En ligne · Certifié",
             text="Syntaxe ES6+ · Programmation asynchrone & promesses · Manipulation du DOM · APIs RESTful"),
    ], "Formation — Licence en informatique (UNEPH / BTI) ; certification JavaScript freeCodeCamp")


def brands(T):
    svg = Svg(400, "Identités de marque — Prelakay, Envouta Accessories, Zephyr, JwetCash")
    heading(svg, T, "Identités de marque", "// branding")
    items = [("brand-prelakay.jpg", "Prelakay", "Marketplace · Haïti"),
             ("brand-envouta.jpg", "Envouta Accessories", "Accessoires"),
             ("brand-zephyr.jpg", "Zephyr", "Produits 100 % bio"),
             ("brand-jwetcash.jpg", "JwetCash", "Paris sportifs")]
    for i, (img, name, cat) in enumerate(items):
        x, y = 40 + i * 225, 98
        svg.image(img, x, y, 205, 205, rx=10)
        svg.add(f'<rect x="{x + .5}" y="{y + .5}" width="204" height="204" rx="10" fill="none" '
                f'stroke="{T["border"]}"/>')
        svg.text(name, x, y + 234, SYN_B, 16, T["text"])
        svg.text(cat, x, y + 256, SYN, 14, T["muted"])
    frame(svg, T)
    return svg


def skills(T):
    svg = Svg(0, "Compétences et langues")
    heading(svg, T, "Compétences", "// stack & savoir-faire")
    svg.css.append(".fill{transform-box:fill-box;transform-origin:0 50%;animation:grow 1.6s cubic-bezier(.2,.8,.2,1) both}"
                   "@keyframes grow{from{transform:scaleX(0)}}")
    groups = [("DÉVELOPPEMENT", ["HTML5", "CSS3", "JavaScript", "TypeScript", "React", "Next.js",
                                 "TailwindCSS", "PHP", "Supabase", "Node.js", "Apps Script"]),
              ("IA & WORKFLOW", ["Claude Code", "Vibecoding", "Automatisation", "SEO", "Git"]),
              ("DESIGN", ["Logo", "Identité visuelle", "Palettes & typographie", "Chartes graphiques"])]
    y = 112
    for label, items in groups:
        svg.text(label, 40, y, MONO_M, 12, T["muted"], ls=2)
        y = chips(svg, T, items, 40, y + 14, 560) + 40
    left = y
    svg.text("LANGUES", 676, 112, MONO_M, 12, T["muted"], ls=2)
    langs = [("Kreyòl ayisyen", "Natif", 1.0), ("Français", "Courant", .85), ("Anglais", "Intermédiaire", .6)]
    y = 150
    for i, (name, level, pct) in enumerate(langs):
        svg.text(name, 676, y, SYN_B, 16, T["text"])
        svg.text(level, 960, y, SYN, 14, T["muted"], anchor="end")
        svg.add(f'<rect x="676" y="{y + 14}" width="284" height="6" rx="3" fill="{T["hair"]}"/>',
                f'<rect class="fill" style="animation-delay:{.3 + i * .2:.1f}s" x="676" y="{y + 14}" '
                f'width="{284 * pct:.0f}" height="6" rx="3" fill="{T["text"]}"/>')
        y += 64
    svg.text("CENTRES D’INTÉRÊT", 676, y + 8, MONO_M, 12, T["muted"], ls=2)
    y = chips(svg, T, ["IA & automatisation", "Illustration", "Finance", "Lecture", "Jeux vidéo"],
              676, y + 22, 284) + 40
    svg.h = max(left, y) - 4
    svg.add(f'<path d="M640 98V{svg.h - 40}" stroke="{T["hair"]}"/>')
    frame(svg, T)
    return svg


def recommendations(T):
    svg = Svg(0, "Recommandations — Emmanuel Josué Noël (CEO, Grandou Agency) et Emmanuel Jules "
                 "(PDG, Perfect Capture) à propos de Prelakay")
    heading(svg, T, "Recommandations", "// ce qu’ils disent de Prelakay")
    quotes = [("Prelakay résout un vrai problème de fond pour Haïti. Vous avez vu juste\u00a0: **indexer les "
               "produits, pas les commerces.** C’est exactement ce qui manquait pour reconnecter la diaspora "
               "au tissu commercial local.", "Emmanuel Josué Noël", "CEO · Grandou Agency", "EJN"),
              ("Avec Prelakay, je crois que mon studio sera plus visible. **Ça change la donne\u00a0:** on devient "
               "visible là où les gens cherchent vraiment, sans passer par des annonces qui coûtent cher.",
               "Emmanuel Jules", "PDG · Perfect Capture", "EJ")]
    bottoms = []
    for i, (q, name, role, ini) in enumerate(quotes):
        x = 40 + i * 480
        svg.text("“", x - 4, 152, CHILLAX, 72, T["muted"], opacity=.6)
        bottoms.append(rich(svg, q, x, 160, 440, 15.5, 25, T["sub"], T["text"]))
    y = max(bottoms) + 46
    for i, (q, name, role, ini) in enumerate(quotes):
        x = 40 + i * 480
        svg.add(f'<circle cx="{x + 22}" cy="{y + 18}" r="22" fill="{T["chip"]}" stroke="{T["border"]}"/>')
        svg.text(ini, x + 22, y + 23, SYN_B, 14, T["text"], anchor="middle")
        svg.text(name, x + 58, y + 14, SYN_B, 15, T["text"])
        svg.text(role, x + 58, y + 35, SYN, 13.5, T["muted"])
    svg.h = y + 76
    frame(svg, T)
    return svg


def button(theme, label, icon, kind):
    size, h = 15, 44
    tw = SYN_B.width(label, size)
    iw = MONO.width(icon, size)
    w = round(tw + iw + 8 + 44)
    svg = Svg(h, label)
    dark = theme == "dark"
    if kind == "primary":
        fill, stroke, fg = (CREAM, CREAM, OBSIDIAN) if dark else (OBSIDIAN, OBSIDIAN, CREAM)
    else:
        fill, stroke, fg = ("none", STONE, CREAM) if dark else ("none", CHARCOAL, OBSIDIAN)
    svg.add(f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="6" fill="{fill}" stroke="{stroke}"/>')
    svg.text(label, 22, 27.5, SYN_B, size, fg)
    svg.text(icon, 22 + tw + 8, 27.5, MONO, size, fg)
    out = svg.render().replace(f'width="{W}" height="{h}" viewBox="0 0 {W} {h}"',
                               f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"')
    return out


def main():
    OUT.mkdir(exist_ok=True)
    cards = dict(header=header, about=about, featured=featured, experience=experience,
                 education=education, brands=brands, skills=skills, recommendations=recommendations)
    for theme, T in THEMES.items():
        for name, fn in cards.items():
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(fn(T).render(), encoding="utf-8")
            print(f"{path.name:28} {path.stat().st_size / 1024:6.1f} Ko")
        for name, label, icon, kind in [("btn-portfolio", "Voir mon portfolio", "↗", "primary"),
                                        ("btn-contact", "Me contacter", "→", "secondary"),
                                        ("btn-cv", "Télécharger mon CV", "↓", "secondary")]:
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(button(theme, label, icon, kind), encoding="utf-8")


if __name__ == "__main__":
    main()
