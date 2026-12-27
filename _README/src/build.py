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


# Monogramme officiel (logo-1-transparent.svg, viewBox 1024).
# Le fichier contient 4 tracés ; on les remet dans l'ordre visuel gauche -> droite.
_LOGO_SRC = (SRC.parent / "logo" / "logo-1-transparent.svg").read_text(encoding="utf-8")
_PATHS = re.findall(r'\sd="([^"]+)"', _LOGO_SRC)
assert len(_PATHS) == 4, "Le logo doit contenir exactement 4 tracés"
LOGO = sorted(_PATHS, key=lambda d: float(re.match(r"M([\d.]+)", d).group(1)))

EASE = "cubic-bezier(.23,1,.32,1)"  # ease-out franc pour toutes les entrées


COPPER = "#D08B5B"  # accent chaud du portfolio, réservé à l'anneau « story »


def logo_group(tf, fill, cls_prefix=None):
    paths = "".join(
        f'<path{f" class={chr(34)}{cls_prefix} b{i + 1}{chr(34)}" if cls_prefix else ""} d="{d}"/>'
        for i, d in enumerate(LOGO))
    return f'<g transform="{tf}" fill="{fill}">{paths}</g>'


def base_css(svg):
    svg.css.append(
        f".up{{animation:up .8s {EASE} both}}@keyframes up{{from{{opacity:0;transform:translateY(12px)}}}}"
        f".pop{{transform-box:fill-box;transform-origin:center;animation:pop .9s {EASE} both}}"
        "@keyframes pop{from{opacity:0;transform:scale(.94)}}"
        ".blink{animation:blink 1s steps(1) infinite}@keyframes blink{50%{opacity:0}}"
        ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}"
        "@keyframes pulse{from{transform:scale(1);opacity:.55}to{transform:scale(3.2);opacity:0}}")


def up(delay, cls="up"):
    return f'<g class="{cls}" style="animation-delay:{delay:.2f}s">'


# --- 1. En-tête de profil (avatar, stats, bio) -----------------------------------------------
def profile(T):
    H = 520
    svg = Svg(H, "mrsaget2003 — Marc-Karlin Saget, développeur web assisté par IA et designer de marque, "
                 "fondateur & CTO de Prelakay. Les Cayes, Haïti. Disponible pour freelance et stage.")
    base_css(svg)
    cx, cy, r = 120, 196, 84
    svg.defs.append(
        f'<linearGradient id="story" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="{COPPER}"/>'
        f'<stop offset=".55" stop-color="{STONE}"/><stop offset="1" stop-color="{CREAM}"/></linearGradient>')
    svg.css.append(f".story{{transform-origin:{cx}px {cy}px;animation:spin 9s linear infinite}}"
                   "@keyframes spin{to{transform:rotate(360deg)}}")

    # Barre du haut : nom d'utilisateur + menu
    svg.add(up(0))
    w = svg.text("mrsaget2003", 24, 64, SYN_B, 28, T["text"])
    svg.add(f'<path d="M{24 + w + 12} 52l6 6 6-6" fill="none" stroke="{T["text"]}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')
    for k in range(3):
        svg.add(f'<path d="M950 {44 + k * 9}h26" stroke="{T["text"]}" stroke-width="2" stroke-linecap="round"/>')
    svg.add("</g>")

    # Avatar avec anneau « story » qui tourne
    svg.add('<g class="pop" style="animation-delay:.05s">',
            f'<circle class="story" cx="{cx}" cy="{cy}" r="{r + 11}" fill="none" stroke="url(#story)" stroke-width="5"/>',
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{CHARCOAL}"/>')
    svg.image("avatar.png", cx - r, cy - r, 2 * r, 2 * r, circle=True, aspect="xMidYMin slice")
    svg.add("</g>")

    # Statistiques
    for i, (num, label) in enumerate([("4", "projets"), ("4", "marques"), ("3", "langues")]):
        x = 440 + i * 200
        svg.add(up(.15 + i * .06))
        svg.text(num, x, 190, CHILLAX, 38, T["text"], anchor="middle")
        svg.text(label, x, 222, SYN, 17, T["sub"], anchor="middle")
        svg.add("</g>")

    # Nom, catégorie, bio
    svg.add(up(.3))
    svg.text("Marc-Karlin Saget", 24, 336, SYN_B, 20, T["text"])
    svg.text("Développeur web & designer de marque", 24, 362, SYN, 16, T["muted"])
    svg.add("</g>")
    bio = ["Fondateur & CTO **@Prelakay** — la marketplace qui met les commerces haïtiens en ligne.",
           "Je construis avec **Claude Code** au quotidien : des sites rapides, propres, prêts pour la prod.",
           "Logos, palettes, chartes : des marques qu’on reconnaît au premier regard."]
    y = 396
    for i, line in enumerate(bio):
        svg.add(up(.36 + i * .05))
        rich(svg, line, 24, y, 950, 16.5, 26, T["sub"], T["text"])
        svg.add("</g>")
        y += 27
    # Localisation (icône épingle)
    svg.add(up(.52),
            f'<path d="M31 {y - 13}a7 7 0 0 1 14 0c0 5.5-7 12-7 12s-7-6.5-7-12z" fill="none" stroke="{T["muted"]}" '
            f'stroke-width="1.6"/><circle cx="38" cy="{y - 13}" r="2.3" fill="{T["muted"]}"/>')
    svg.text("Les Cayes, Haïti · Remote · Kreyòl · Français · English", 54, y, SYN, 15.5, T["muted"])
    svg.add("</g>")
    y += 30
    svg.add(up(.58),
            f'<circle class="pulse" cx="38" cy="{y - 5}" r="4.5" fill="{T["dot"]}"/>',
            f'<circle cx="38" cy="{y - 5}" r="4.5" fill="{T["dot"]}"/>')
    w = svg.text("Disponible", 54, y, SYN_B, 16, T["text"])
    svg.text(" pour freelance & stage", 54 + w, y, SYN, 16, T["sub"])
    svg.add("</g>")
    svg.h = y + 22
    return svg


# --- 2. Boutons (largeur égale, comme sur Instagram) ------------------------------------------
def button(theme, label, kind):
    w, h = 320, 44
    svg = Svg(h, label)
    dark = theme == "dark"
    if kind == "primary":
        fill, fg = (CREAM, OBSIDIAN) if dark else (OBSIDIAN, CREAM)
    else:
        fill, fg = ("#2B2926", CREAM) if dark else ("#EFEAE0", OBSIDIAN)
    svg.add(f'<rect width="{w}" height="{h}" rx="8" fill="{fill}"/>')
    svg.text(label, w / 2, 28, SYN_B, 16, fg, anchor="middle")
    return svg.render().replace(f'width="{W}" height="{h}" viewBox="0 0 {W} {h}"',
                                f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"')


# --- 3. Stories à la une + onglets + grille de publications ------------------------------------
def icon(svg, kind, x, y, color):
    """Icône au trait, centrée sur (x, y)."""
    st = f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "code":
        svg.add(f'<path d="M{x - 8} {y - 9}l-9 9 9 9M{x + 8} {y - 9}l9 9-9 9M{x + 3} {y - 13}l-6 26" {st}/>')
    elif kind == "ia":
        svg.add(f'<path d="M{x - 4} {y - 4}l4-12 4 12 12 4-12 4-4 12-4-12-12-4z" {st}/>'
                f'<path d="M{x + 13} {y - 15}v6M{x + 10} {y - 12}h6" {st}/>')
    elif kind == "brand":
        svg.add(logo_group(f"translate({x - 512 * .045:.1f} {y - 519 * .045:.1f}) scale(.045)", color))
    elif kind == "pin":
        svg.add(f'<path d="M{x - 10} {y - 5}a10 10 0 0 1 20 0c0 8-10 17-10 17s-10-9-10-17z" {st}/>'
                f'<circle cx="{x}" cy="{y - 5}" r="3.5" {st}/>')
    elif kind == "book":
        svg.add(f'<path d="M{x} {y - 9}c-5-4-12-4-17-2v20c5-2 12-2 17 2 5-4 12-4 17-2v-20c-5-2-12-2-17 2zM{x} {y - 9}v20" {st}/>')
    elif kind == "game":
        svg.add(f'<rect x="{x - 18}" y="{y - 10}" width="36" height="20" rx="10" {st}/>'
                f'<path d="M{x - 10} {y}h7M{x - 6.5} {y - 3.5}v7" {st}/>'
                f'<circle cx="{x + 7}" cy="{y - 2}" r="1.4" fill="{color}"/><circle cx="{x + 11}" cy="{y + 2}" r="1.4" fill="{color}"/>')
    elif kind == "grid":
        svg.add(f'<rect x="{x - 11}" y="{y - 11}" width="22" height="22" rx="3" {st}/>'
                f'<path d="M{x - 3.7} {y - 11}v22M{x + 3.7} {y - 11}v22M{x - 11} {y - 3.7}h22M{x - 11} {y + 3.7}h22" {st}/>')
    elif kind == "reel":
        svg.add(f'<rect x="{x - 11}" y="{y - 11}" width="22" height="22" rx="6" {st}/>'
                f'<path d="M{x - 11} {y - 5}h22M{x - 4} {y - 11}l3 6M{x + 3} {y - 11}l3 6" {st}/>'
                f'<path d="M{x - 2} {y + 1}v6l5-3z" fill="{color}"/>')
    elif kind == "tag":
        svg.add(f'<rect x="{x - 11}" y="{y - 11}" width="22" height="22" rx="4" {st}/>'
                f'<circle cx="{x}" cy="{y - 2}" r="3.5" {st}/><path d="M{x - 6} {y + 8}c1-4 11-4 12 0" {st}/>')


def feed(T):
    gap, size = 4, (W - 8) / 3
    top = 300
    H = round(top + 2 * size + gap)
    svg = Svg(H, "Stories à la une (Code, IA, Branding, Haïti, Lecture, Jeux) et publications : "
                 "monogramme mrsaget2003 sur casquette et carte de visite, manifeste Build. Design. Ship.")
    base_css(svg)
    svg.css.append(
        ".bar{transform-box:fill-box;transform-origin:50% 100%;animation:rise 1s " + EASE + " both}"
        ".b1{animation-delay:1.1s}.b2{animation-delay:1.18s}.b3{animation-delay:1.26s}.b4{animation-delay:1.34s}"
        "@keyframes rise{from{opacity:0;transform:translateY(90px)}}"
        ".glint{animation:glint 7s ease-in-out 2.4s infinite both}"
        "@keyframes glint{0%{transform:translateX(-200px)}35%,100%{transform:translateX(240px)}}")

    # Stories à la une
    stories = [("code", "Code"), ("ia", "IA"), ("brand", "Branding"), ("pin", "Haïti"), ("book", "Lecture"),
               ("game", "Jeux")]
    for i, (kind, label) in enumerate(stories):
        x, y = 92 + i * 163, 92
        svg.add(up(.05 + i * .05, "pop"),
                f'<circle cx="{x}" cy="{y}" r="47" fill="none" stroke="{T["chipb"]}" stroke-width="1.5"/>',
                f'<circle cx="{x}" cy="{y}" r="41" fill="{T["chip"]}"/>')
        icon(svg, kind, x, y, T["text"])
        svg.text(label, x, y + 80, SYN_B, 15, T["text"], anchor="middle")
        svg.add("</g>")

    # Onglets
    ty = 248
    svg.add(f'<path d="M0 {ty - 34}H{W}" stroke="{T["hair"]}"/>',
            f'<path d="M{W / 6 - 60} {ty - 34}h120" stroke="{T["text"]}" stroke-width="2"/>')
    for i, kind in enumerate(["grid", "reel", "tag"]):
        icon(svg, kind, W / 6 + i * W / 3, ty, T["text"] if i == 0 else T["muted"])

    # Grille 3 × 2
    def tile(i):
        return (i % 3) * (size + gap), top + (i // 3) * (size + gap)

    def clip_tile(x, y):
        cid = svg.uid("p")
        svg.defs.append(f'<clipPath id="{cid}"><rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}"/></clipPath>')
        return cid

    def photo(i, name, badge=None):
        x, y = tile(i)
        svg.add(up(.5 + i * .07))
        svg.image(name, round(x, 1), round(y, 1), round(size, 1), round(size, 1))
        if badge == "carousel":
            svg.add(f'<path d="M{x + size - 36} {y + 14}h16a4 4 0 0 1 4 4v16" fill="none" stroke="#fff" stroke-width="2"/>'
                    f'<rect x="{x + size - 42}" y="{y + 20}" width="20" height="20" rx="3" fill="#fff"/>')
        elif badge == "reel":
            icon(svg, "reel", x + size - 30, y + 30, "#fff")
        svg.add("</g>")

    # 1. Casquette (face)
    photo(0, "post-cap-face.jpg", "carousel")

    # 2. Manifeste typographique
    x, y = tile(1)
    svg.add(up(.57), f'<g clip-path="url(#{clip_tile(x, y)})">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" fill="{NIGHT}"/>')
    for k, word in enumerate(["Build.", "Design.", "Ship."]):
        svg.add(up(.9 + k * .12))
        svg.text(word, x + 34, y + 112 + k * 70, CHILLAX, 60, CREAM if k < 2 else STONE)
        svg.add("</g>")
    svg.text("— MRSAGET2003", x + 34, y + size - 30, MONO_M, 11.5, STONE, ls=2.5, opacity=.7)
    svg.add("</g></g>")

    # 3. Carte de visite
    photo(2, "post-card.jpg")

    # 4. Code
    x, y = tile(3)
    svg.add(up(.71), f'<g clip-path="url(#{clip_tile(x, y)})">',
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" fill="{OBSIDIAN}"/>')
    for k in range(3):
        svg.add(f'<circle cx="{x + 32 + k * 18}" cy="{y + 34}" r="5" fill="{CHARCOAL}"/>')
    lines = [[("const ", STONE), ("who", CREAM), (" = ", STONE), ('"mrsaget2003"', "#E3C9A8"), (";", STONE)],
             [("// dev · design · builder", "#958E83")],
             [],
             [("export default", STONE), (" {", CREAM)],
             [("  think, build, ship", CREAM)],
             [("};", CREAM)]]
    ly = y + 100
    for k, parts in enumerate(lines):
        svg.add(up(1.0 + k * .1))
        lx = x + 32
        for txt, col in parts:
            lx += svg.text(txt, lx, ly, MONO, 16.5, col)
        if k == len(lines) - 1:
            svg.add(f'<rect class="blink" x="{lx + 4:.1f}" y="{ly - 14}" width="9" height="18" fill="{STONE}"/>')
        svg.add("</g>")
        ly += 33
    svg.add("</g></g>")

    # 5. Casquette (profil)
    photo(4, "post-cap-side.jpg", "reel")

    # 6. Monogramme
    x, y = tile(5)
    tf = f"translate({x + size / 2 - 512 * .3:.1f} {y + size / 2 - 519 * .3 - 10:.1f}) scale(.3)"
    svg.defs.append(f'<clipPath id="mono">{"".join(f"<path transform={chr(34)}{tf}{chr(34)} d={chr(34)}{d}{chr(34)}/>" for d in LOGO)}</clipPath>'
                    f'<linearGradient id="glint" x1="0" x2="1"><stop offset="0" stop-color="{CREAM}" stop-opacity="0"/>'
                    f'<stop offset=".5" stop-color="{CREAM}" stop-opacity=".35"/><stop offset="1" stop-color="{CREAM}" stop-opacity="0"/></linearGradient>')
    svg.add(up(.85), f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" fill="{CREAM}"/>',
            logo_group(tf, OBSIDIAN, "bar"),
            f'<g clip-path="url(#mono)"><rect class="glint" x="{x + 60:.1f}" y="{y:.1f}" width="90" height="{size:.1f}" '
            f'fill="url(#glint)" transform="skewX(-14)"/></g>')
    svg.text("18.19°N · 73.75°W", x + size / 2, y + size - 30, MONO, 12, CHARCOAL, anchor="middle", ls=1)
    svg.add("</g>")
    return svg


def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.svg"):
        old.unlink()
    for theme, T in THEMES.items():
        for name, fn in [("profile", profile), ("feed", feed)]:
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(fn(T).render(), encoding="utf-8")
            print(f"{path.name:22} {path.stat().st_size / 1024:6.1f} Ko")
        for name, label, kind in [("btn-portfolio", "Portfolio", "primary"),
                                  ("btn-contact", "Message", "secondary"),
                                  ("btn-cv", "CV", "secondary")]:
            (OUT / f"{name}-{theme}.svg").write_text(button(theme, label, kind), encoding="utf-8")


if __name__ == "__main__":
    main()
