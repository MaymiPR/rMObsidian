"""Draw reMarkable page templates (.template JSON) as SVG, for the rMObsidian Server.

Format reference: RemarkableCustomTemplates, docs/template-format.md
(https://github.com/cuttlefisch/RemarkableCustomTemplates). This is an independent
implementation from that documentation.

Coordinates: a template is drawn on a canvas of TEMPLATE_W x TEMPLATE_H (the Paper Pro
Move uses 814 x 1454). The server's pages use the reMarkable's stroke units with
x = 0 in the middle of the page, so template x maps to page x = x - TEMPLATE_W / 2.
"""

import json
import math
import re
from pathlib import Path

TOKEN = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|([A-Za-z_]\w*)|(&&|\|\||==|!=|>=|<=|[-+*/()?:<>!]))")


# ---------- expressions ----------

class Expr:
    """Small, safe evaluator for template expressions: + - * / ( ) comparisons && || ! ?:"""

    def __init__(self, text, names):
        self.tokens = []
        pos, text = 0, str(text)
        while pos < len(text):
            m = TOKEN.match(text, pos)
            if not m or m.end() == pos:
                if text[pos:].strip() == "":
                    break
                raise ValueError(f"bad expression {text!r}")
            num, ident, op = m.groups()
            self.tokens.append(("n", float(num)) if num else ("i", ident) if ident else ("o", op))
            pos = m.end()
        self.names, self.i = names, 0

    def value(self):
        v = self.ternary()
        if self.i != len(self.tokens):
            raise ValueError("unexpected token")
        return v

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None)

    def take(self, op=None):
        t = self.peek()
        if op is not None and t != ("o", op):
            raise ValueError(f"expected {op}")
        self.i += 1
        return t

    def ternary(self):
        cond = self.binary(0)
        if self.peek() == ("o", "?"):
            self.take("?")
            a = self.ternary()
            self.take(":")
            b = self.ternary()
            return a if cond else b
        return cond

    LEVELS = [("||",), ("&&",), ("==", "!="), ("<", ">", "<=", ">="), ("+", "-"), ("*", "/")]

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek()[0] == "o" and self.peek()[1] in self.LEVELS[level]:
            op = self.take()[1]
            right = self.binary(level + 1)
            left = {
                "||": lambda a, b: float(bool(a) or bool(b)), "&&": lambda a, b: float(bool(a) and bool(b)),
                "==": lambda a, b: float(a == b), "!=": lambda a, b: float(a != b),
                "<": lambda a, b: float(a < b), ">": lambda a, b: float(a > b),
                "<=": lambda a, b: float(a <= b), ">=": lambda a, b: float(a >= b),
                "+": lambda a, b: a + b, "-": lambda a, b: a - b,
                "*": lambda a, b: a * b, "/": lambda a, b: a / b if b else 0.0,
            }[op](left, right)
        return left

    def unary(self):
        t = self.peek()
        if t == ("o", "-"):
            self.take()
            return -self.unary()
        if t == ("o", "+"):
            self.take()
            return self.unary()
        if t == ("o", "!"):
            self.take()
            return float(not self.unary())
        if t == ("o", "("):
            self.take()
            v = self.ternary()
            self.take(")")
            return v
        if t[0] == "n":
            self.take()
            return t[1]
        if t[0] == "i":
            self.take()
            if t[1] not in self.names:
                raise ValueError(f"unknown name {t[1]}")
            return self.names[t[1]]
        raise ValueError("unexpected end")


def ev(value, names):
    if isinstance(value, (int, float)):
        return float(value)
    return Expr(value, names).value()


def color(value, names, default):
    if value is None:
        return default
    if isinstance(value, str) and value.startswith("#"):
        return value
    if isinstance(value, str) and value in names and isinstance(names[value], str):
        return names[value]
    return default


# ---------- drawing ----------

def tile_range(start, size, lo, hi, mode):
    """Tile indices covering [lo, hi) for one axis (repeat modes from the format docs)."""
    if size <= 0 or mode in (None, 0, "0"):
        return range(0, 1)
    if isinstance(mode, (int, float)):
        return range(0, max(1, int(mode)))
    if mode in ("down", "right"):
        return range(0, max(1, math.ceil((hi - start) / size)))
    if mode == "up":
        return range(min(0, math.floor((lo - start) / size)), 1)
    if mode == "infinite":
        first = math.floor((lo - start) / size)
        return range(first, max(first + 1, math.ceil((hi - start) / size)))
    return range(0, 1)


def path_d(data, names):
    out = []
    for tok in data:
        if tok in ("M", "L", "C", "Z"):
            out.append(tok)
        else:
            out.append(f"{ev(tok, names):.2f}")
    return " ".join(out)


def draw_items(items, names, ox, oy, view, out):
    for item in items:
        kind = item.get("type")
        if kind == "group":
            bb = item.get("boundingBox", {})
            x, y = ev(bb.get("x", 0), names), ev(bb.get("y", 0), names)
            w, h = ev(bb.get("width", 0), names), ev(bb.get("height", 0), names)
            rep = item.get("repeat") or {}
            rows, cols = rep.get("rows"), rep.get("columns")
            if isinstance(rows, str) and rows not in ("down", "up", "right", "infinite"):
                rows = ev(rows, names)
            if isinstance(cols, str) and cols not in ("down", "up", "right", "infinite"):
                cols = ev(cols, names)
            child = dict(names, parentWidth=w, parentHeight=h)
            lo_x, hi_x, lo_y, hi_y = view
            for r in tile_range(oy + y, h, lo_y, hi_y, rows):
                for c in tile_range(ox + x, w, lo_x, hi_x, cols):
                    draw_items(item.get("children", []), child, ox + x + c * w, oy + y + r * h, view, out)
        elif kind == "path":
            stroke = color(item.get("strokeColor"), names, "#000000")
            fill = color(item.get("fillColor"), names, "none")
            width = ev(item.get("strokeWidth", 1), names)
            out.append(f'<path transform="translate({ox:.2f} {oy:.2f})" d="{path_d(item["data"], names)}" '
                       f'stroke="{stroke}" stroke-width="{width:.2f}" fill="{fill}"/>')
        elif kind == "text":
            pos = item.get("position", {})
            size = ev(item.get("fontSize", 24), names)
            names_t = dict(names, textWidth=0.6 * size * len(item.get("text", "")))
            x, y = ev(pos.get("x", 0), names_t), ev(pos.get("y", 0), names_t)
            txt = (item.get("text", "").replace("&", "&amp;").replace("<", "&lt;"))
            out.append(f'<text x="{ox + x:.2f}" y="{oy + y + size:.2f}" font-size="{size:.2f}" '
                       f'font-family="sans-serif" fill="#000000">{txt}</text>')


def render_template(path: Path, template_w, template_h, view):
    """Return SVG elements for a .template file. `view` = (x_min, x_max, y_min, y_max) in
    template coordinates: the area that must be covered (pages can be taller than the screen)."""
    t = json.loads(Path(path).read_text())
    landscape = t.get("orientation") == "landscape"
    w, h = (template_h, template_w) if landscape else (template_w, template_h)
    names = {"templateWidth": w, "templateHeight": h, "paperOriginX": w / 2 - h / 2,
             "paperOriginY": 0, "parentWidth": w, "parentHeight": h}
    for entry in t.get("constants", []):
        for key, value in entry.items():
            if isinstance(value, str) and value.startswith("#"):
                names[key] = value
            else:
                try:
                    names[key] = ev(value, names)
                except ValueError:
                    names[key] = value
    names.setdefault("foreground", "#000000")
    out = []
    draw_items(t.get("items", []), names, 0.0, 0.0, view, out)
    return out, landscape


def hexagon_grid(side, center_x, center_y, view):
    """Pointy-top hexagons with the given side, one centred at (center_x, center_y).
    For templates the reMarkable draws itself (no .template file), measured on the device."""
    col = math.sqrt(3) * side
    row = 1.5 * side
    x_min, x_max, y_min, y_max = view
    r0 = math.floor((y_min - center_y) / row) - 1
    r1 = math.ceil((y_max - center_y) / row) + 1
    out = []
    for r in range(r0, r1 + 1):
        cy = center_y + r * row
        shift = col / 2 if r % 2 else 0
        c0 = math.floor((x_min - center_x - shift) / col) - 1
        c1 = math.ceil((x_max - center_x - shift) / col) + 1
        for c in range(c0, c1 + 1):
            cx = center_x + shift + c * col
            pts = [(cx + side * math.cos(math.radians(60 * k - 30)),
                    cy + side * math.sin(math.radians(60 * k - 30))) for k in range(6)]
            out.append('<path d="M ' + " L ".join(f"{px:.2f} {py:.2f}" for px, py in pts)
                       + ' Z" stroke="#000000" stroke-width="1" fill="none"/>')
    return out
