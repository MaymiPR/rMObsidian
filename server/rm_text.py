"""Draw a page's typed text into its SVG, laid out like the reMarkable does it.

The .rm file stores the text, its paragraph styles and the text box (pos_x, pos_y, width),
not where each line ends up: the reMarkable works that out with its own fonts. This module
does the same layout with open fonts of the same widths, and draws every letter as an
outline (so the image looks the same in any app, with no fonts needed to view it).

Fonts: the reMarkable uses reMarkable Sans and reMarkable Serif, which are built into its
notes app. Noto Sans and EB Garamond (both SIL Open Font License) have nearly the same
widths at the sizes below, so lines break in the same places.

Measured from a photo of a firmware 3.29 page (page units, 817 x 1452 per page):
  body and list text 30 high, one line every 68; first baseline 53 below the text box top
  title 66 (serif), subheading 1 50 (serif), subheading 2 33.5 (bold sans)
  baseline to baseline: body -> title 169, title -> subheading 1 111,
  subheading 1 -> subheading 2 86, subheading 2 -> list 64.5
  list text 52 in from the text box, 47 more per level; markers just left of the text

Ink drawn on typed text is stored relative to a character (its "anchor"). layout() gives
every character a position on the line where it lands, so that ink follows the text.
"""

import os
from pathlib import Path
from xml.sax.saxutils import escape

FONTS_DIR = Path(os.environ.get("FONTS_DIR", "/app/fonts"))
SANS = "NotoSans[wdth,wght].ttf"
SERIF = "EBGaramond[wght].ttf"
INK = "#1f1f1f"

# style: font file, weight, size, above (top of line to baseline), below (baseline to next
# line's top), pitch (baseline to baseline when a paragraph wraps)
STYLES = {
    "body":  (SANS, 400, 30.0, 46.0, 22.0, 68.0),
    "list":  (SANS, 400, 30.0, 46.0, 22.0, 68.0),
    "title": (SERIF, 400, 66.0, 139.0, 30.0, 86.0),
    "sub1":  (SERIF, 400, 50.0, 81.0, 20.0, 66.0),
    "sub2":  (SANS, 600, 33.5, 66.0, 13.5, 48.0),
}
FIRST_PAD = 7.0      # extra space above the very first line
LIST_X = 52.0        # list text, from the left of the text box
LEVEL_X = 47.0       # per list level
ANCHOR_UP = 70.0     # a line's anchor sits this far above its baseline (as in rmc)

_FONTS = {}


class Font:
    """One font at one weight: advance widths and glyph outlines (font units)."""

    def __init__(self, file, weight):
        from fontTools.ttLib import TTFont
        from fontTools.varLib.instancer import instantiateVariableFont
        font = TTFont(FONTS_DIR / file)
        if "fvar" in font:
            axes = {a.axisTag: a for a in font["fvar"].axes}
            pins = {"wght": weight}
            if "wdth" in axes:
                pins["wdth"] = 100
            font = instantiateVariableFont(font, pins)
        self.font = font
        self.upm = font["head"].unitsPerEm
        self.cmap = font.getBestCmap()
        self.hmtx = font["hmtx"]
        self.glyphs = font.getGlyphSet()
        self.paths = {}
        self.key = f"{Path(file).stem.split('[')[0]}{weight}"

    def glyph(self, ch):
        return self.cmap.get(ord(ch)) or self.cmap.get(ord("?"), ".notdef")

    def advance(self, ch, size):
        return self.hmtx[self.glyph(ch)][0] * size / self.upm

    def path(self, name):
        if name not in self.paths:
            from fontTools.pens.svgPathPen import SVGPathPen
            pen = SVGPathPen(self.glyphs)
            self.glyphs[name].draw(pen)
            self.paths[name] = pen.getCommands()
        return self.paths[name]


def font(file, weight):
    if (file, weight) not in _FONTS:
        _FONTS[(file, weight)] = Font(file, weight)
    return _FONTS[(file, weight)]


def char_font(style, bold, italic):
    file, weight = style[0], style[1]
    if bold:
        weight = max(weight, 700)
    if italic:
        file = file.replace("[", "-Italic[")
        if not (FONTS_DIR / file).exists():
            file = style[0]
    return font(file, weight)


def paragraph_kind(code, extra):
    """('title' | 'sub1' | 'sub2' | 'body' | 'bullet' | 'number' | 'check', level, tick)

    tick: None (not a box), 'open', 'done' or 'part' (a top box with some ticked below).
    """
    level = 0
    if extra.get(2) == 3:
        level = extra.get(3, 0) & 0x0F
    elif code in (5, 8, 9, 11):
        level = 1
    state = (extra.get(3, 0) >> 8) if extra.get(2) == 3 else 0
    if code == 2:
        return "title", 0, None
    if code == 3:
        return ("sub1" if extra.get(2) == 2 and extra.get(3) == 3 else "sub2"), 0, None
    if code in (4, 5):
        return "bullet", level, None
    if code in (10, 11):
        return "number", level, None
    if code in (6, 7, 8, 9):
        if code in (7, 9) or state & 1:
            tick = "done"
        elif state == 2:
            tick = "part"
        else:
            tick = "open"
        return "check", level, tick
    return "body", 0, None


def number_label(n, level):
    if level == 1:
        s = ""
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(97 + r) + s
        return s + "."
    if level >= 2:
        out = ""
        for v, r in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                     (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            while n >= v:
                out += r
                n -= v
        return out + "."
    return f"{n}."


def wrap(chars, width, size):
    """Split [(ch, id, font)] into lines that fit `width`, breaking after spaces."""
    lines, line, w, last_space = [], [], 0.0, -1
    for c in chars:
        cw = c[2].advance(c[0], size)
        if line and w + cw > width and c[0] != " ":
            if last_space >= 0:
                lines.append(line[:last_space + 1])
                line = line[last_space + 1:]
            else:
                lines.append(line)
                line = []
            w = sum(x[2].advance(x[0], size) for x in line)
            last_space = max((k for k, x in enumerate(line) if x[0] == " "), default=-1)
        line.append(c)
        w += cw
        if c[0] == " ":
            last_space = len(line) - 1
    lines.append(line)
    return lines


def layout(root_text, text_document, style_extra, crdt_id):
    """Lines to draw, the anchor position of every character, and the text's bottom."""
    doc = text_document.from_scene_item(root_text)
    x0, width = root_text.pos_x, root_text.width
    anchors, drawn, counters = {}, [], {}
    baseline, below = None, 0.0
    for para in doc.contents:
        code = int(para.style.value)
        extra = style_extra.get((para.start_id.part1, para.start_id.part2), {})
        kind, level, tick = paragraph_kind(code, extra)
        style = STYLES["list" if kind in ("bullet", "number", "check") else kind]
        size, above, pitch = style[2], style[3], style[5]
        if baseline is None:
            baseline = root_text.pos_y + FIRST_PAD + above
        else:
            baseline += below + above
        chars = [(ch, cid, char_font(style, s.properties.get("font-weight") == "bold",
                                     s.properties.get("font-style") == "italic"))
                 for s in para.contents for ch, cid in zip(s.s, s.i)]
        marker = None
        if kind == "number":
            counters = {k: v for k, v in counters.items() if k <= level}
            counters[level] = counters.get(level, 0) + 1
            marker = ("number", number_label(counters[level], level))
        else:
            if kind != "body" or chars:
                counters = {}
            if kind == "bullet":
                marker = ("bullet", level)
            elif kind == "check":
                marker = ("check", tick)
        left = x0 + (LIST_X + level * LEVEL_X if marker else 0)
        lines = wrap(chars, x0 + width - left, size) if chars else [[]]
        anchors[para.start_id] = baseline - ANCHOR_UP
        for k, line in enumerate(lines):
            if k:
                baseline += pitch
            for c in line:
                anchors[c[1]] = baseline - ANCHOR_UP
            drawn.append((left, baseline, style, line, marker if k == 0 else None,
                          tick == "done"))
        below = style[4]
    if baseline is None:
        baseline = root_text.pos_y
    # Ink can be anchored to a letter that was deleted later; the reMarkable keeps deleted
    # letters in place (as tombstones), so the ink stays on that line. Give every deleted
    # letter (and formatting code) the line of the next letter still there.
    from rmscene.crdt_sequence import CrdtSequence
    from rmscene.text import expand_text_items
    pending, last = [], None
    for cid in CrdtSequence(expand_text_items(root_text.items.sequence_items())):
        if cid in anchors:
            last = anchors[cid]
            for p in pending:
                anchors[p] = last
            pending = []
        else:
            pending.append(cid)
    for p in pending:
        anchors[p] = last if last is not None else baseline - ANCHOR_UP
    first = drawn[0][1] if drawn else baseline
    anchors[crdt_id(0, 281474976710654)] = first - ANCHOR_UP
    anchors[crdt_id(0, 281474976710655)] = baseline
    return drawn, anchors, baseline + below


def draw(drawn):
    """SVG elements (page units) for the lines from layout(): letters as outlines."""
    defs, body = {}, []
    for left, baseline, style, line, marker, struck in drawn:
        size = style[2]
        if marker:
            body.append(_marker(marker, left, baseline, size, defs))
        x, end = left, left
        for ch, _, f in line:
            if not ch.isspace():
                body.append(_use(f, ch, x, baseline, size, defs))
                end = x + f.advance(ch, size)
            x += f.advance(ch, size)
        text_w = end - left
        if struck and text_w > 0:
            y = baseline - size * 0.3
            body.append(f'<path d="M{left:.1f} {y:.1f}H{left + text_w:.1f}" stroke="{INK}" stroke-width="2"/>')
    return (f'<g fill="{INK}"><defs>' + "".join(defs.values()) + "</defs>"
            + "".join(body) + "</g>")


def _use(f, ch, x, baseline, size, defs):
    name = f.glyph(ch)
    gid = "rm-" + f.key + "-" + "".join(c if c.isalnum() else "_" for c in name)
    if gid not in defs:
        defs[gid] = f'<path id="{gid}" d="{f.path(name)}"/>'
    s = size / f.upm
    return f'<use href="#{gid}" transform="translate({x:.1f} {baseline:.1f}) scale({s:.5f} {-s:.5f})"/>'


def _marker(marker, text_x, baseline, size, defs):
    kind, value = marker
    if kind == "bullet":
        cx, cy = text_x - 22, baseline - 7.5
        if value == 0:
            return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.2"/>'
        if value == 1:
            return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.6" fill="none" stroke="{INK}" stroke-width="1.6"/>'
        return f'<path d="M{cx - 4:.1f} {cy:.1f}H{cx + 4:.1f}" stroke="{INK}" stroke-width="1.8"/>'
    if kind == "number":
        f = font(SANS, 400)
        w = sum(f.advance(c, size) for c in value)
        x = text_x - 17 - w
        out = []
        for c in value:
            out.append(_use(f, c, x, baseline, size, defs))
            x += f.advance(c, size)
        return "".join(out)
    # checkbox: 23 square, its bottom on the baseline, ending 17 before the text
    s, bx, by = 23.0, text_x - 40, baseline - 23
    if value == "done":
        return (f'<rect x="{bx:.1f}" y="{by:.1f}" width="{s}" height="{s}"/>'
                f'<path d="M{bx + 5:.1f} {by + 12:.1f}L{bx + 9.5:.1f} {by + 16.5:.1f}L{bx + 18:.1f} {by + 7:.1f}" '
                f'fill="none" stroke="white" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')
    box = (f'<rect x="{bx + 0.9:.1f}" y="{by + 0.9:.1f}" width="{s - 1.8}" height="{s - 1.8}" '
           f'fill="none" stroke="{INK}" stroke-width="1.8"/>')
    if value == "part":
        box += f'<path d="M{bx + 6:.1f} {by + s / 2:.1f}H{bx + s - 6:.1f}" stroke="{INK}" stroke-width="2.4"/>'
    return box
