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


def header(T):
    H, cover_h, cx, cy = 640, 300, 140, 300
    svg = Svg(H, "Marc-Karlin Saget — Développeur web assisté par IA, designer d’identité de marque, "
                 "fondateur & CTO de Prelakay",
              "Étudiant en informatique aux Cayes (Haïti). Disponible pour freelance et stage.")
    card = svg.uid("card")
    logo_tf = "translate(696.7 -5.7) scale(.3)"
    svg.defs.append(
        f'<clipPath id="{card}"><rect width="{W}" height="{H}" rx="12"/></clipPath>'
        '<pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">'
        f'<path d="M32 0H0V32" fill="none" stroke="{CREAM}" stroke-opacity=".055"/></pattern>'
        '<linearGradient id="fade" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity=".1"/>'
        '<stop offset=".7" stop-color="#fff"/></linearGradient>'
        f'<mask id="gridmask"><rect width="{W}" height="{cover_h}" fill="url(#fade)"/></mask>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{STONE}" stop-opacity=".24"/>'
        f'<stop offset="1" stop-color="{STONE}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset=".55" stop-color="{NIGHT}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{NIGHT}" stop-opacity=".85"/></linearGradient>'
        f'<linearGradient id="glint" x1="0" x2="1"><stop offset="0" stop-color="{OBSIDIAN}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{OBSIDIAN}" stop-opacity=".55"/>'
        f'<stop offset="1" stop-color="{OBSIDIAN}" stop-opacity="0"/></linearGradient>'
        '<filter id="grain" x="0" y="0" width="100%" height="100%">'
        '<feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/>'
        '<feColorMatrix type="saturate" values="0"/></filter>'
        f'<clipPath id="logoclip">{"".join(f"<path transform={chr(34)}{logo_tf}{chr(34)} d={chr(34)}{d}{chr(34)}/>" for d in LOGO)}</clipPath>')
    svg.css.append(
        f".bar{{transform-box:fill-box;transform-origin:50% 100%;animation:rise 1s {EASE} both}}"
        ".b1{animation-delay:.2s}.b2{animation-delay:.28s}.b3{animation-delay:.36s}.b4{animation-delay:.44s}"
        "@keyframes rise{from{opacity:0;transform:translateY(90px)}}"
        ".glint{animation:glint 7s ease-in-out 1.8s infinite both}"
        "@keyframes glint{0%{transform:translateX(-220px)}35%,100%{transform:translateX(260px)}}"
        ".glow{animation:drift 18s ease-in-out infinite alternate}"
        "@keyframes drift{from{transform:translate(-110px,10px)}to{transform:translate(90px,-10px)}}"
        ".dust{animation:dust linear infinite both}"
        "@keyframes dust{0%{transform:translateY(0);opacity:0}20%{opacity:.9}80%{opacity:.9}100%{transform:translateY(-70px);opacity:0}}"
        f".pop{{transform-box:fill-box;transform-origin:center;animation:pop .9s {EASE} .1s both}}"
        "@keyframes pop{from{opacity:0;transform:scale(.94)}}"
        f".ring{{transform-origin:{cx}px {cy}px;animation:spin 60s linear infinite}}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        f".up{{animation:up .8s {EASE} both}}"
        "@keyframes up{from{opacity:0;transform:translateY(12px)}}"
        ".fade{animation:fade 1.2s ease .6s both}@keyframes fade{from{opacity:0}}"
        ".blink{animation:blink 1s steps(1) infinite}@keyframes blink{50%{opacity:0}}"
        ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}"
        "@keyframes pulse{from{transform:scale(1);opacity:.55}to{transform:scale(3.2);opacity:0}}")

    def up(delay):
        return f'<g class="up" style="animation-delay:{delay:.2f}s">'

    # ---- Couverture (sombre dans les deux thèmes, comme une vraie photo de couverture)
    svg.add(f'<g clip-path="url(#{card})">',
            f'<rect width="{W}" height="{cover_h}" fill="{NIGHT}"/>',
            f'<rect width="{W}" height="{cover_h}" fill="url(#grid)" mask="url(#gridmask)"/>',
            f'<ellipse class="glow" cx="800" cy="140" rx="330" ry="210" fill="url(#glow)"/>',
            f'<rect width="{W}" height="{cover_h}" filter="url(#grain)" opacity=".07"/>')
    # Poussière lumineuse : quelques particules qui montent lentement (positions fixes, rendu déterministe)
    import random
    rnd = random.Random(2003)
    for _ in range(18):
        x, y = rnd.uniform(330, 980), rnd.uniform(70, 290)
        dur, delay, r = rnd.uniform(6, 12), -rnd.uniform(0, 12), rnd.choice([.8, 1, 1.2, 1.5])
        svg.add(f'<circle class="dust" style="animation-duration:{dur:.1f}s;animation-delay:{delay:.1f}s" '
                f'cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="{CREAM}" opacity=".5"/>')
    bars = "".join(f'<path class="bar b{i + 1}" d="{d}"/>' for i, d in enumerate(LOGO))
    svg.add(f'<g transform="{logo_tf}" fill="{CREAM}">{bars}</g>',
            f'<g clip-path="url(#logoclip)"><rect class="glint" x="700" y="0" width="120" height="{cover_h}" '
            f'fill="url(#glint)" transform="skewX(-14)"/></g>')
    svg.add(f'<rect y="{cover_h - 110}" width="{W}" height="110" fill="url(#shade)"/>')
    svg.add('<g class="fade">')
    w = svg.text("MRSAGET2003", 40, 48, MONO_M, 12, CREAM, ls=3, opacity=.85)
    svg.add(f'<path d="M{40 + w + 14} 43.5h56" stroke="{STONE}" stroke-opacity=".45"/>')
    svg.text("PORTFOLIO", 40 + w + 84, 48, MONO_M, 12, STONE, ls=3, opacity=.7)
    svg.text("18.19°N · 73.75°W", W - 40, cover_h - 20, MONO, 11.5, STONE, anchor="end", ls=1, opacity=.55)
    svg.add("</g>")

    # ---- Terminal : les rôles se tapent puis s'effacent en boucle (SMIL)
    x0, y0, size = 300, 190, 22
    svg.text("~/les-cayes $ whoami", x0, y0 - 42, MONO, 14, STONE, opacity=.6)
    roles = ["Développeur web assisté par IA", "Designer d’identité de marque", "Fondateur & CTO @Prelakay",
             "Vibecoder — Claude Code", "Étudiant en informatique"]
    period, slot = 15.0, 3.0
    for i, role in enumerate(roles):
        cum = MONO.cumulative(role, size)
        n = len(cum) - 1
        times, vals = [], []
        for k in range(n + 1):
            times.append(k * 1.2 / n); vals.append(cum[k])
        for k in range(n, -1, -1):
            times.append(2.6 + (n - k) * 0.25 / n); vals.append(cum[k])
        times.append(slot); vals.append(0)
        kt = ";".join(f"{t / period:.4f}" for t in times) + ";1"
        vw = ";".join(f"{v:.1f}" for v in vals) + ";0"
        vx = ";".join(f"{x0 + v + 2:.1f}" for v in vals) + f";{x0}"
        anim = (f'dur="{period}s" begin="{i * slot}s" repeatCount="indefinite" calcMode="discrete" '
                f'keyTimes="{kt}"')
        cid = svg.uid("type")
        # Rendu statique (sans animation) : seul le premier rôle reste affiché
        base_w, base_op = (cum[-1], 1) if i == 0 else (0, 0)
        svg.defs.append(f'<clipPath id="{cid}"><rect x="{x0}" y="{y0 - 26}" height="36" width="{base_w:.1f}">'
                        f'<animate attributeName="width" values="{vw}" {anim}/></rect></clipPath>')
        parts, _ = svg.uses(MONO, role, size)
        s = size / MONO.upem
        svg.add(f'<g clip-path="url(#{cid})"><g transform="translate({x0} {y0}) scale({s:.5f} {-s:.5f})" '
                f'fill="{CREAM}">{parts}</g></g>')
        svg.add(f'<g opacity="{base_op}"><animate attributeName="opacity" values="1;0" '
                f'keyTimes="0;{slot / period:.4f}" dur="{period}s" begin="{i * slot}s" '
                f'repeatCount="indefinite" calcMode="discrete"/>'
                f'<rect class="blink" x="{x0 + base_w + 2:.1f}" y="{y0 - 19}" width="11" height="24" fill="{STONE}">'
                f'<animate attributeName="x" values="{vx}" {anim}/></rect></g>')
    svg.add("</g>")  # fin du clip de la carte

    # ---- Photo de profil + anneau « disponible » qui tourne
    svg.add('<g class="pop">',
            f'<circle cx="{cx}" cy="{cy}" r="101" fill="{T["bg"]}"/>',
            f'<circle cx="{cx}" cy="{cy}" r="95" fill="{STONE}"/>')
    ring = "DISPONIBLE • FREELANCE & STAGE • OPEN TO WORK • "
    step, rsize, ring_parts = 360 / len(ring), 11, []
    for k, ch in enumerate(ring):
        if ch == " ":
            continue
        parts, gw = svg.uses(MONO_M, ch, rsize)
        s = rsize / MONO_M.upem
        ring_parts.append(f'<g transform="rotate({k * step:.2f} {cx} {cy}) translate({cx - gw / 2:.2f} {cy - 81.5}) '
                          f'scale({s:.5f} {-s:.5f})">{parts}</g>')
    svg.add(f'<g class="ring" fill="{OBSIDIAN}">{"".join(ring_parts)}</g>',
            f'<circle cx="{cx}" cy="{cy}" r="77" fill="{CHARCOAL}"/>')
    svg.image("avatar.png", cx - 77, cy - 77, 154, 154, circle=True, aspect="xMidYMin slice")
    svg.add("</g>")

    # ---- Identité
    svg.add(up(.35))
    svg.text("Marc-Karlin Saget", 272, 362, CHILLAX, 42, T["text"])
    svg.add("</g>", up(.42))
    last = rich(svg, "Développeur web assisté par IA · Designer d’identité de marque · "
                     "**Fondateur & CTO @Prelakay**", 272, 397, 400, 17, 24, T["sub"], T["text"])
    svg.add("</g>", up(.49))
    y = last + 32
    w = svg.text("Les Cayes, Haïti · Remote · ", 272, y, SYN, 15, T["muted"])
    svg.text("mrsaget2003.netlify.app", 272 + w, y, SYN_B, 15, T["text"])
    svg.add("</g>")

    # ---- Colonne entreprise / formation (comme sur LinkedIn)
    svg.add(up(.5))
    svg.image("prelakay.jpg", 700, 332, 42, 42, rx=8)
    svg.text("Prelakay", 756, 358, SYN_B, 16, T["text"])
    svg.add("</g>", up(.57))
    svg.add(f'<rect x="700" y="390" width="42" height="42" rx="8" fill="{CREAM}" stroke="{T["border"]}"/>')
    svg.image("bti.png", 704, 394, 34, 34, aspect="xMidYMid meet")
    svg.text("Université Épiscopale", 756, 407, SYN_B, 16, T["text"])
    svg.text("d’Haïti — BTI", 756, 428, SYN_B, 16, T["text"])
    svg.add("</g>")

    # ---- Encadré « Disponible pour travailler »
    by = 476
    svg.add(up(.62),
            f'<rect x="40" y="{by}" width="920" height="64" rx="10" fill="{T["chip"]}" stroke="{T["border"]}"/>',
            f'<circle class="pulse" cx="66" cy="{by + 32}" r="5" fill="{T["dot"]}"/>',
            f'<circle cx="66" cy="{by + 32}" r="5" fill="{T["dot"]}"/>')
    svg.text("Disponible pour travailler", 86, by + 27, SYN_B, 16, T["text"])
    svg.text("Freelance & stage — sites web, identités de marque et produits assistés par IA", 86, by + 49,
             SYN, 14, T["sub"])
    svg.text("HT · FR · EN", 936, by + 37, MONO, 12.5, T["muted"], anchor="end", ls=1)
    svg.add("</g>")

    # ---- Principales compétences : puces qui arrivent en cascade
    sy = 566
    svg.add(up(.7))
    svg.text("STACK", 40, sy + 19, MONO_M, 12, T["muted"], ls=2)
    svg.add("</g>")
    x = 112
    for i, item in enumerate(["Claude Code", "React", "Next.js", "TypeScript", "TailwindCSS", "Supabase",
                              "PHP", "Identité de marque", "SEO"]):
        cw = MONO.width(item, 12.5) + 24
        if x + cw > 960:
            break
        svg.add(up(.76 + i * .05),
                f'<rect x="{x:.1f}" y="{sy}" width="{cw:.1f}" height="28" rx="6" fill="{T["chip"]}" '
                f'stroke="{T["chipb"]}"/>')
        svg.text(item, x + 12, sy + 18.5, MONO, 12.5, T["chipt"])
        svg.add("</g>")
        x += cw + 8

    svg.body.insert(0, f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="{T["bg"]}"/>')
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="none" stroke="{T["border"]}"/>')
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
    return svg.render().replace(f'width="{W}" height="{h}" viewBox="0 0 {W} {h}"',
                                f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"')


def main():
    OUT.mkdir(exist_ok=True)
    for theme, T in THEMES.items():
        path = OUT / f"header-{theme}.svg"
        path.write_text(header(T).render(), encoding="utf-8")
        print(f"{path.name:24} {path.stat().st_size / 1024:6.1f} Ko")
        for name, label, icon, kind in [("btn-portfolio", "Voir mon portfolio", "↗", "primary"),
                                        ("btn-contact", "Me contacter", "→", "secondary"),
                                        ("btn-cv", "Télécharger mon CV", "↓", "secondary")]:
            (OUT / f"{name}-{theme}.svg").write_text(button(theme, label, icon, kind), encoding="utf-8")


if __name__ == "__main__":
    main()
