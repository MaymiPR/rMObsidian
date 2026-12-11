"""Draw a page's ink in its SVG, close to how the reMarkable shows it.

Each point in a .rm stroke carries x, y, pressure, speed, direction and width. The width
field is the drawn width in page units times 4, and already includes the pen size, the
pressure and the tilt (measured on a Paper Pro Move, firmware 3.29). So every tool starts
from width / 4, and differs only in how the stroke is filled:

  solid    ballpoint, fineliner, marker, calligraphy: opaque ink
  bristles the paintbrush: streaks along the stroke, one per bristle. Each bristle
           touches the paper only above its own pressure, the outer ones first, so a
           light or tilted stroke is a broken smear with darker edges and a firm one is
           solid with a few light streaks
  grain    pencil and mechanical pencil: ink shows
           only where the paper's tooth catches it; the lighter the pressure, the fewer
           grains (three densities, chosen per stroke)
  glaze    highlighter and shader: see-through; a stroke covers itself once, but strokes
           laid over each other build up, as on the reMarkable

A stroke is written as one group, so its round-capped pieces never double up where they
meet (rmc draws each piece with its own opacity, which leaves dark dots along the line).
"""

import itertools
import statistics
from xml.sax.saxutils import quoteattr

from rmscene.scene_items import Pen as P, PenColor as C

# Colours as the reMarkable draws them: taken from a screenshot of its screen (firmware 3.29).
# The e-paper shows them softer; the image keeps the reMarkable's own values.
PALETTE = {
    C.BLACK: (0, 0, 0),
    C.GRAY: (144, 144, 144),
    C.WHITE: (255, 255, 255),
    C.YELLOW: (255, 255, 0),
    C.YELLOW_2: (255, 255, 0),
    C.GREEN: (0, 255, 0),
    C.GREEN_2: (0, 255, 0),
    C.PINK: (255, 192, 203),
    C.BLUE: (0, 0, 255),
    C.RED: (255, 0, 0),
    C.CYAN: (0, 255, 255),
    C.MAGENTA: (255, 0, 255),
    C.GRAY_OVERLAP: (144, 144, 144),
    C.HIGHLIGHT: (255, 237, 117),
}
SHADER_GREY = (0, 0, 0)  # drawn at SHADER_ALPHA: one layer is (200, 200, 200) on white

PENCILS = {P.PENCIL_1, P.PENCIL_2}
MECHANICAL = {P.MECHANICAL_PENCIL_1, P.MECHANICAL_PENCIL_2}
BRUSHES = {P.PAINTBRUSH_1, P.PAINTBRUSH_2}
HIGHLIGHTERS = {P.HIGHLIGHTER_1, P.HIGHLIGHTER_2}
SHADERS = {P.SHADER}
ERASERS = {P.ERASER, P.ERASER_AREA}

# The paper's tooth: noise fixed to the page, turned into a mask. Three densities.
# Each grained stroke gets its own filter covering just that stroke, because a filter is
# worked out over its whole area and a page-sized one per stroke is very slow to draw.
GRAIN = {"dense": 0.22, "mid": 0.40, "sparse": 0.55}
# Measured against a screenshot of the reMarkable's screen; see draw tests in the repo notes.
TUNE = {
    "pencil_width": 0.9, "pencil_flat": 0.7, "pencil_cut": (0.73, 0.48),   # cut = a - b * pressure
    "mech_width": 0.75, "mech_cut": (0.62, 0.35),
    "marker_width": 0.75, "brush_width": 0.8,
    "brush_solid_below": 10, "brush_need": (0.22, 0.6), "brush_dry_cut": 0.45,
    "shader_alpha": 0.26, "grain_sharpness": 40,
}
_ids = itertools.count(1)


def defs(box=None):
    """Start a new page: filter ids count from 1 again, so the same page always gives the
    same SVG (its file name is a hash of the content). Filters sit next to each stroke."""
    global _ids
    _ids = itertools.count(1)
    return ""


def _grain_filter(fid, cut, x, y, w, h):
    k = TUNE["grain_sharpness"]  # steep: each grain is either inked or bare, as on the reMarkable
    return (f'<filter id="{fid}" filterUnits="userSpaceOnUse" x="{x:.1f}" y="{y:.1f}" '
            f'width="{w:.1f}" height="{h:.1f}" color-interpolation-filters="sRGB">'
            f'<feTurbulence type="fractalNoise" baseFrequency="1.6" numOctaves="2" seed="7"/>'
            f'<feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 '
            f'{k} 0 0 0 {-k * cut:.2f}" result="tooth"/>'
            f'<feComposite in="SourceGraphic" in2="tooth" operator="in"/></filter>')


# Highlighter inks as the reMarkable's screen shows them (measured from a screenshot).
HIGHLIGHTER_RGB = {
    C.YELLOW: (255, 237, 117), C.YELLOW_2: (255, 237, 117), C.HIGHLIGHT: (255, 237, 117),
    C.GREEN: (172, 255, 133), C.GREEN_2: (172, 255, 133),
    C.PINK: (242, 158, 255), C.MAGENTA: (242, 158, 255),
}


def highlighter_rgb(color):
    if color in HIGHLIGHTER_RGB:
        return HIGHLIGHTER_RGB[color]
    return tuple(int(v + 0.55 * (255 - v)) for v in PALETTE.get(color, (255, 237, 117)))


def colour(item):
    rgba = getattr(item, "color_rgba", None)
    if rgba is not None:
        return tuple(rgba[:3])
    if item.tool in HIGHLIGHTERS:
        return highlighter_rgb(item.color)
    if item.tool in SHADERS and item.color == C.HIGHLIGHT:
        return SHADER_GREY
    return PALETTE.get(item.color, PALETTE[C.BLACK])


def style(item):
    """(fill kind, width factor, opacity, line cap) for this stroke."""
    tool = item.tool
    pressure = statistics.median(p.pressure for p in item.points) / 255
    if tool in ERASERS:
        return None
    if tool in PENCILS:
        a, b = TUNE["pencil_cut"]
        return a - b * pressure, TUNE["pencil_width"], 1.0, "round"
    if tool in MECHANICAL:
        a, b = TUNE["mech_cut"]
        return a - b * pressure, TUNE["mech_width"], 1.0, "round"
    if tool in BRUSHES:
        return "bristles", TUNE["brush_width"], 1.0, "round"
    if tool in HIGHLIGHTERS:
        return "glaze", 1.0, 1.0, "butt"
    if tool in SHADERS:
        return "glaze", 1.0, TUNE["shader_alpha"], "round"
    if tool in (P.MARKER_1, P.MARKER_2):
        return "solid", TUNE["marker_width"], 1.0, "round"
    return "solid", 1.0, 1.0, "round"


def draw_stroke(item, output, scale, xx, yy):
    points = item.points
    if not points:
        return
    s = style(item)
    if s is None:
        return
    fill, factor, opacity, cap = s
    r, g, b = colour(item)
    attrs = f'opacity="{opacity:.2f}"'
    cut = fill if isinstance(fill, float) else None
    if cut is not None:
        pad = scale(max(p.width for p in points) / 4) + 2
        xs = [xx(p.x) for p in points]
        ys = [yy(p.y) for p in points]
        fid = f"rm-grain-{next(_ids)}"
        output.write(_grain_filter(fid, cut, min(xs) - pad, min(ys) - pad,
                                   max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad))
        attrs += f' filter="url(#{fid})"'
    if fill == "glaze":
        attrs += ' style="mix-blend-mode:multiply"'
    output.write(f'<g {attrs} fill="none" stroke="rgb({r},{g},{b})" stroke-linecap="{cap}" '
                 f'stroke-linejoin="round">')
    if fill == "bristles":
        _bristles(output, points, scale, xx, yy, factor)
    elif len(points) == 1 and (points[0].pressure < 30 or cut is not None):
        pass  # a barely-there touch, or a pencil tap: the reMarkable leaves no dot
    elif len(points) == 1:
        p = points[0]
        w = _width(item, p, factor)
        output.write(f'<circle cx="{xx(p.x):.2f}" cy="{yy(p.y):.2f}" r="{scale(w) / 2:.3f}" '
                     f'fill="rgb({r},{g},{b})" stroke="none"/>')
    else:
        # Pieces of steady width; a new piece starts when the width changes by 1/2 unit.
        piece, width = [points[0]], None
        for p in points[1:]:
            w = _width(item, p, factor)
            if width is None:
                width = w
            if abs(w - width) > 0.5 and len(piece) > 1:
                _polyline(output, piece, width, scale, xx, yy)
                piece, width = [piece[-1]], w
            piece.append(p)
        _polyline(output, piece, width or 1.0, scale, xx, yy)
    output.write("</g>\n")


def _width(item, p, factor):
    w = max(p.width / 4 * factor, 0.6)
    if item.tool in PENCILS and w > 10:
        # a pencil laid flat marks less of its width than it reports
        w = 10 + (w - 10) * TUNE["pencil_flat"]
    return w


def _polyline(output, pts, width, scale, xx, yy):
    coords = " ".join(f"{xx(p.x):.2f},{yy(p.y):.2f}" for p in pts)
    output.write(f'<polyline stroke-width="{scale(width):.3f}" points={quoteattr(coords)}/>')


def _bristles(output, points, scale, xx, yy, factor=1.0, count=16):
    """The paintbrush, bristle by bristle (measured against a screenshot of the reMarkable).
    Where the brush presses, the bristles overlap into solid ink with the odd pale streak;
    where it lifts or is laid flat, single bristles drag thin, speckled lines. Fixed per
    stroke, so a page always draws the same. The brush reports at least 64 (of 255)."""
    import math
    import random
    rnd = random.Random(int(points[0].x * 31 + points[0].y * 17))
    length = sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(points, points[1:]))
    if length < 4:
        return  # a dab leaves next to nothing on the reMarkable
    if max(p.width for p in points) / 4 * factor < TUNE["brush_solid_below"]:
        # a narrow brush line shows no bristles: one solid line
        coords = " ".join(f"{xx(p.x):.2f},{yy(p.y):.2f}" for p in points)
        width = statistics.median(p.width for p in points) / 4 * factor
        output.write(f'<polyline stroke-width="{scale(width):.3f}" points="{coords}"/>')
        return
    press = [p.pressure / 255 for p in points]
    normals = []
    for k, p in enumerate(points):
        a = points[max(k - 1, 0)]
        b = points[min(k + 1, len(points) - 1)]
        dx, dy = b.x - a.x, b.y - a.y
        n = math.hypot(dx, dy) or 1.0
        normals.append((-dy / n, dx / n))
    solid, dry = [], []
    top = max(p.width for p in points) / 4 * factor
    for i in range(count):
        side = (i + 0.5) / count - 0.5                 # -0.5 .. 0.5 across the width
        edge = abs(side) * 2                            # 0 in the middle, 1 at the edge
        lo, hi = TUNE["brush_need"]
        need = rnd.uniform(lo, hi) * (1 - 0.4 * edge)
        width = top / count * rnd.uniform(1.6, 2.4)
        wobble, phase = rnd.uniform(0.2, 0.6), rnd.uniform(0, 6.3)  # bristles aren't straight
        run, state = [], None
        for k, (p, (nx, ny)) in enumerate(zip(points, normals)):
            q = press[k]
            now = "solid" if q > need + 0.15 else "dry" if q > need - 0.25 else None
            off = side * p.width / 4 * factor + wobble * math.sin(k * 0.7 + phase)
            xy = f"{xx(p.x + nx * off):.2f},{yy(p.y + ny * off):.2f}"
            if now != state:
                if state and len(run) > 1:
                    (solid if state == "solid" else dry).append((width, run))
                run = run[-1:] if run else []
                state = now
            run.append(xy)
        if state and len(run) > 1:
            (solid if state == "solid" else dry).append((width, run))
    for width, run in solid:
        output.write(f'<polyline stroke-width="{scale(width):.3f}" points="{" ".join(run)}"/>')
    if dry:
        xs = [xx(p.x) for p in points]
        ys = [yy(p.y) for p in points]
        pad = scale(top) + 2
        fid = f"rm-grain-{next(_ids)}"
        output.write(_grain_filter(fid, TUNE["brush_dry_cut"], min(xs) - pad, min(ys) - pad,
                                   max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad))
        output.write(f'<g filter="url(#{fid})">')
        for width, run in dry:
            output.write(f'<polyline stroke-width="{scale(width * 0.4):.3f}" points="{" ".join(run)}"/>')
        output.write("</g>")


GLYPH_SEEN = set()   # (colour id, rgba) pairs already reported in the log


def glyph_colour(item):
    """The fill for a snapped highlight. Some firmware stores no real colour in the
    optional RGBA field of a snapped highlight (it reads back as black), so a black or
    see-through value there is ignored and the colour id decides; a black id, or the
    shared "highlight" id with no usable RGBA, means the default yellow highlighter."""
    rgba = getattr(item, "color_rgba", None)
    key = (int(item.color), rgba)
    if key not in GLYPH_SEEN:
        GLYPH_SEEN.add(key)
        print(f"Snapped highlight colour: id {int(item.color)} ({item.color.name}), rgba {rgba}", flush=True)
    if rgba is not None and rgba[3] > 0 and max(rgba[:3]) > 40:
        return tuple(rgba[:3])
    if item.color in (C.BLACK, C.WHITE):
        return (255, 237, 117)
    return highlighter_rgb(item.color)


def draw_glyph_range(item, output, scale):
    """A highlight snapped to a PDF's text: its rectangles, in the highlighter's ink."""
    r, g, b = glyph_colour(item)
    output.write(f'<g fill="rgb({r},{g},{b})" style="mix-blend-mode:multiply">')
    for rect in item.rectangles:
        output.write(f'<rect x="{scale(rect.x):.2f}" y="{scale(rect.y):.2f}" '
                     f'width="{scale(rect.w):.2f}" height="{scale(rect.h):.2f}"/>')
    output.write("</g>\n")
