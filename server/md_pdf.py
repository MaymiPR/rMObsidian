"""Turn an Obsidian note into a PDF sized for the reMarkable Paper Pro Move.

The page is the size of the reMarkable's screen (91.8 x 163.2 mm), so the PDF opens at 100%
with nothing to zoom. Obsidian's own syntax is converted first:

  front matter (properties)      dropped
  %% comments %%                 dropped
  a single line break            a line break, as Obsidian shows it
  ![[image.png|300]]             the image, from anywhere in the vault
  ![alt](image.png)              the same, also when the path is not relative to the note
  ![[Other note]]                the other note's text, in a marked block (two levels deep)
  ![[Other note#Heading]]        only that section; ![[Other note#^id]] only that block
  [[Note|label]] / [[Note]]      the label / the note's name
  ==highlight==                  highlighted
  #tag                           a small label
  > [!note] Title                a callout in its type's colour, with its title
  - [ ] / - [x]                  check boxes
  $x^2$ and $$...$$              typeset maths (ziamath; LaTeX it cannot read stays as typed)
  ```python                      code with syntax colours (Pygments)
  text ^block-id                 the block id is hidden

Mermaid diagrams, Dataview queries and other plugin output need Obsidian itself to draw
them; they stay as the text you typed, under a small label.
"""

import base64
import html
import re
import urllib.parse
from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

PAGE_W_MM, PAGE_H_MM = 91.8, 163.2    # Paper Pro Move screen: 954 x 1696 px at 264 ppi
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}
EMBED_DEPTH = 2                       # a note inside a note inside a note, and no further

FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
COMMENT = re.compile(r"%%.*?%%", re.S)
FENCE = re.compile(r"^(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^(?P=fence)[ \t]*$", re.S | re.M)
INLINE_CODE = re.compile(r"`[^`\n]+`")
MATH_BLOCK = re.compile(r"\$\$(.+?)\$\$", re.S)
MATH_INLINE = re.compile(r"(?<![\\$\w])\$(?!\s)([^$\n]+?)(?<![\s\\])\$(?![\w$])")
EMBED = re.compile(r"!\[\[([^\]|#]+)(?:#([^\]|]*))?(?:\|([^\]]*))?\]\]")
MD_IMAGE = re.compile(r'!\[([^\]]*)\]\(\s*<?([^)>\s]+)>?(?:\s+"[^"]*")?\s*\)')
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
HIGHLIGHT = re.compile(r"==(?=\S)(.+?)(?<=\S)==")
BLOCK_ID = re.compile(r"[ \t]+\^[\w-]+[ \t]*$", re.M)
TAG = re.compile(r"(?<![\w/&#])#([A-Za-z_][\w/-]*)")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
CALLOUT = re.compile(r"^((?:>[ \t]*)+)\[!([\w-]+)\][+-]?[ \t]*(.*)$", re.M)

# Callout types in Obsidian's own groups: (types, border and title colour, background tint).
CALLOUT_GROUPS = {
    "blue": ("note info todo", "#2f6fbd", "#e8f0fa"),
    "teal": ("abstract summary tldr", "#0f8f8f", "#e3f4f4"),
    "green": ("tip hint important success check done", "#2e8b3d", "#e6f4e8"),
    "amber": ("question help faq", "#b07a00", "#fbf1d8"),
    "orange": ("warning caution attention", "#c8600a", "#fdebd9"),
    "red": ("failure fail missing danger error bug", "#c0322b", "#fbe6e4"),
    "purple": ("example", "#7a4fc0", "#efe8fa"),
    "grey": ("quote cite", "#666666", "#eeeeee"),
}
CALLOUT_COLOUR = {name: group for group, (names, _, _) in CALLOUT_GROUPS.items() for name in names.split()}
PLUGIN_BLOCKS = ("mermaid", "dataview", "dataviewjs", "tasks", "query", "excalidraw")


TEXT_SIZES = {"small": 8.0, "medium": 9.0, "large": 10.5}     # body text, in points


def css(fonts_dir, text_size="medium"):
    """The stylesheet. Every type size is scaled together from the body size."""
    k = TEXT_SIZES.get(text_size, 9.0) / 9.0
    sheet = _css(fonts_dir)
    if k != 1:
        sheet = re.sub(r"font-size: ([\d.]+)pt", lambda m: f"font-size: {float(m.group(1)) * k:.2f}pt", sheet)
    return sheet


def _css(fonts_dir):
    # The upright and the italic design are two files; without the second one, italic text
    # is drawn upright.
    sans = Path(fonts_dir) / "NotoSans[wdth,wght].ttf"
    italic = Path(fonts_dir) / "NotoSans-Italic[wdth,wght].ttf"
    face = f'@font-face {{ font-family: "Noto Sans"; src: url("{sans.as_uri()}"); }}' if sans.exists() else ""
    if sans.exists() and italic.exists():
        face += f'\n@font-face {{ font-family: "Noto Sans"; font-style: italic; src: url("{italic.as_uri()}"); }}'
    callouts = "\n".join(
        f"blockquote.callout-{g} {{ border-left-color: {c}; background: {t}; }} "
        f"blockquote.callout-{g} > p > .callout-title {{ color: {c}; }}"
        for g, (_, c, t) in CALLOUT_GROUPS.items())
    return face + f"""
@page {{ size: {PAGE_W_MM}mm {PAGE_H_MM}mm; margin: 6mm 5mm 7mm 5mm;
        @bottom-right {{ content: counter(page) " / " counter(pages); font-size: 6.5pt; color: #777; }} }}
html {{ font-family: "Noto Sans", sans-serif; font-size: 9pt; line-height: 1.38; color: #000; }}
h1 {{ font-size: 15pt; margin: 0 0 3mm; }}
h2 {{ font-size: 12.5pt; margin: 4mm 0 2mm; }}
h3 {{ font-size: 10.5pt; margin: 3mm 0 1.5mm; }}
h4, h5, h6 {{ font-size: 9.5pt; margin: 2.5mm 0 1mm; }}
h1, h2, h3, h4, h5, h6 {{ break-after: avoid; }}
p {{ margin: 0 0 2mm; }}
ul, ol {{ margin: 0 0 2mm; padding-left: 5mm; }}
li {{ margin: 0.4mm 0; }}
li.task-list-item {{ list-style: none; margin-left: -4mm; }}
li.task-list-item .box {{ margin-right: 1.2mm; font-size: 10pt; }}
img {{ max-width: 100%; height: auto; }}
code {{ font-family: monospace; font-size: 8pt; background: #eee; padding: 0 0.6mm; }}
pre {{ background: #f3f3f3; padding: 2mm; font-size: 7.5pt; white-space: pre-wrap; overflow-wrap: anywhere; }}
pre code {{ background: none; padding: 0; }}
blockquote {{ margin: 0 0 2mm; padding: 0.5mm 0 0.5mm 3mm; border-left: 0.6mm solid #999; color: #333; }}
blockquote.callout {{ border-left: 1mm solid #666; background: #eee; color: #000; padding: 1.5mm 2.5mm;
                     border-radius: 0.8mm; break-inside: avoid; }}
blockquote.callout > :last-child {{ margin-bottom: 0; }}
.callout-title {{ display: block; font-weight: bold; margin-bottom: 1mm; }}
{callouts}
.embed {{ border-left: 0.6mm solid #bbb; padding: 0 0 0 2.5mm; margin: 0 0 2mm; }}
.embed-title {{ font-size: 7pt; color: #666; margin: 0 0 1mm; }}
.embed > :last-child {{ margin-bottom: 0; }}
.tag {{ font-size: 7.5pt; background: #e8f0fa; color: #2f6fbd; padding: 0 1mm; border-radius: 1.5mm; }}
.math-block {{ text-align: center; margin: 0 0 2mm; }}
img.math {{ vertical-align: middle; }}
.plugin-note {{ font-size: 7pt; color: #666; margin: 0 0 0.5mm; }}
mark {{ background: #ffed75; }}
table {{ border-collapse: collapse; margin: 0 0 2mm; font-size: 8pt; max-width: 100%; }}
th, td {{ border: 0.25mm solid #888; padding: 0.8mm 1.5mm; overflow-wrap: break-word; }}
table.tight {{ font-size: 7pt; }}
table.tight th, table.tight td {{ padding: 0.6mm 0.9mm; overflow-wrap: anywhere; }}
th {{ background: #eee; }}
tr {{ break-inside: avoid; }}
hr {{ border: 0; border-top: 0.3mm solid #999; margin: 3mm 0; }}
a {{ color: #000; }}
"""


def find_file(vault, name):
    """A vault file by name, as Obsidian finds it: an exact path first, then any file of
    that name anywhere (the shortest path wins)."""
    name = name.strip()
    direct = vault / name
    if direct.is_file():
        return direct
    hits = sorted((p for p in vault.rglob(Path(name).name) if p.is_file() and ".obsidian" not in p.parts),
                  key=lambda p: len(p.parts))
    return hits[0] if hits else None


def section_of(text, anchor):
    """The part of a note that ![[Note#anchor]] shows: a heading with everything under it,
    or the one block marked ^id. The whole text if the anchor is not found."""
    lines = text.split("\n")
    if anchor.startswith("^"):
        for k, line in enumerate(lines):
            if re.search(r"(^|\s)" + re.escape(anchor) + r"\s*$", line):
                a = k
                while a > 0 and lines[a - 1].strip():
                    a -= 1
                return "\n".join(lines[a:k + 1])
        return text
    want = anchor.strip().lower()
    for k, line in enumerate(lines):
        m = HEADING.match(line)
        if m and m.group(2).strip().lower() == want:
            level = len(m.group(1))
            end = len(lines)
            for j in range(k + 1, len(lines)):
                h = HEADING.match(lines[j])
                if h and len(h.group(1)) <= level:
                    end = j
                    break
            return "\n".join(lines[k:end])
    return text


def math_image(tex, block):
    """LaTeX -> an SVG image tag, or None if ziamath is missing or cannot read it."""
    size = 24 if block else 22
    try:
        import ziamath
        eq = ziamath.Latex(tex.strip(), size=size, inline=not block)
        svg = eq.svg()
        width, height = eq.getsize()
    except Exception:
        return None
    data = base64.b64encode(svg.encode()).decode()
    k = 9.0 / size * 1.05                 # the equation's own size -> the page's 9 pt text
    return (f'<img class="math" alt="" src="data:image/svg+xml;base64,{data}" '
            f'style="width: {width * k:.1f}pt; height: {height * k:.1f}pt">')


def obsidian_to_markdown(text, vault, note_dir=None, depth=0, used=None, light=False):
    """Obsidian syntax -> plain Markdown/HTML; also returns the files the note embeds.
    light=True skips the slow part (typesetting maths), for when only that list is wanted."""
    used = [] if used is None else used
    text = FRONT_MATTER.sub("", text, count=1)
    text = COMMENT.sub("", text)

    # Code is taken out first, so nothing below changes what is inside it. Finished pieces
    # of HTML (maths) are parked the same way, so later steps cannot break them.
    kept = []

    def park(piece):
        kept.append(piece)
        return f"\x00{len(kept) - 1}\x00"

    text = FENCE.sub(lambda m: park(m.group(0)), text)
    text = INLINE_CODE.sub(lambda m: park(m.group(0)), text)

    def math(m, block):
        img = math_image(m.group(1), block)
        if img is None:
            return m.group(0)
        return park(f'\n\n<div class="math-block">{img}</div>\n\n' if block else img)

    if not light:
        text = MATH_BLOCK.sub(lambda m: math(m, True), text)
        text = MATH_INLINE.sub(lambda m: math(m, False), text)

    def image_tag(f, size, alt=""):
        used.append(f)
        px = size.split("x")[0] if size else ""
        # Obsidian sizes are screen pixels; a phone shows about 4 per mm
        width = f' style="width: {int(px) / 4:.0f}mm"' if px.isdigit() else ""
        return f'<img src="{f.as_uri()}" alt="{html.escape(alt)}"{width}>'

    def embed(m):
        target, anchor, size = m.group(1).strip(), m.group(2), m.group(3)
        if Path(target).suffix.lower() in IMAGE_EXT:
            f = find_file(vault, target)
            return image_tag(f, size) if f else f"*(missing image: {html.escape(target)})*"
        f = find_file(vault, target if Path(target).suffix else target + ".md")
        if f is None or f.suffix.lower() != ".md" or depth >= EMBED_DEPTH:
            return f"*{html.escape(Path(target).stem)}*"
        used.append(f)
        inner = FRONT_MATTER.sub("", f.read_text(encoding="utf-8"), count=1)
        if anchor:
            inner = section_of(inner, anchor)
        inner, _ = obsidian_to_markdown(inner, vault, f.parent, depth + 1, used, light)
        label = html.escape(f.stem + (" > " + anchor if anchor and not anchor.startswith("^") else ""))
        return f'\n\n<div class="embed"><div class="embed-title">{label}</div>\n\n{inner}\n\n</div>\n\n'

    text = EMBED.sub(embed, text)

    def md_image(m):
        alt, target = m.group(1), urllib.parse.unquote(m.group(2))
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):    # http:, data:, file: stay as they are
            return m.group(0)
        alt, _, size = alt.partition("|")
        f = (note_dir / target) if note_dir and (note_dir / target).is_file() else find_file(vault, target)
        return image_tag(f, size, alt) if f else f"*(missing image: {html.escape(target)})*"

    text = MD_IMAGE.sub(md_image, text)
    text = WIKILINK.sub(lambda m: m.group(2) or Path(m.group(1)).stem, text)
    text = HIGHLIGHT.sub(r"<mark>\1</mark>", text)
    text = BLOCK_ID.sub("", text)
    text = "\n".join(line if HEADING.match(line) or "<img " in line or "<div " in line
                     else TAG.sub(r'<span class="tag">#\1</span>', line) for line in text.split("\n"))
    text = CALLOUT.sub(lambda m: f'{m.group(1)}<span class="callout-title" data-kind="{m.group(2).lower()}">'
                                 f'{html.escape(m.group(3) or m.group(2).replace("-", " ").title())}</span>', text)
    for _ in range(2):                    # parked pieces can hold parked pieces (code inside an embed)
        text = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)
    return text, used


def highlight(code, lang, attrs):
    """Fenced code -> coloured HTML. Blocks that only an Obsidian plugin can draw get a label."""
    lang = (lang or "").strip().lower()
    if lang in PLUGIN_BLOCKS:
        return f'<pre data-plugin="{html.escape(lang)}"><code>{html.escape(code)}</code></pre>'   # labelled in render()
    try:
        from pygments import highlight as colour
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_by_name
        lexer = get_lexer_by_name(lang) if lang else None
    except Exception:
        lexer = None
    if lexer is None:
        return ""                         # markdown-it's own plain rendering
    return "<pre><code>" + colour(code, lexer, HtmlFormatter(nowrap=True, noclasses=True, style="default")) + "</code></pre>"


def fit_table(m):
    """A table with many columns, or with a word too long for its column, is set smaller
    and may break words; other tables keep their words whole."""
    table = m.group(0)
    first_row = re.search(r"<tr>.*?</tr>", table, re.S)
    columns = len(re.findall(r"<t[hd]\b", first_row.group(0))) if first_row else 0
    longest = max((len(w) for w in re.sub(r"<[^>]+>", " ", table).split()), default=0)
    if columns >= 6 or longest > max(8, 60 // max(columns, 1)):
        return table.replace("<table>", '<table class="tight">', 1)
    return table


def render(note: Path, vault: Path, out: Path, fonts_dir="/app/fonts", text_size="medium"):
    """Write the note as a PDF. Returns the files it embeds (to notice when they change)."""
    from weasyprint import CSS, HTML
    text, used = obsidian_to_markdown(note.read_text(encoding="utf-8"), vault, note.parent)
    md = (MarkdownIt("commonmark", {"html": True, "linkify": False, "breaks": True, "highlight": highlight})
          .enable(["table", "strikethrough"]).use(tasklists_plugin).use(footnote_plugin))
    body = md.render(text)
    # check boxes as characters (form fields don't print well)
    body = re.sub(r'<input class="task-list-item-checkbox"[^>]*checked[^>]*>', '<span class="box">☑</span>', body)
    body = re.sub(r'<input class="task-list-item-checkbox"[^>]*>', '<span class="box">☐</span>', body)
    body = re.sub(r'<blockquote>\n<p><span class="callout-title" data-kind="([\w-]+)">',
                  lambda m: f'<blockquote class="callout callout-{CALLOUT_COLOUR.get(m.group(1), "blue")}">\n'
                            f'<p><span class="callout-title">', body)
    body = re.sub(r'(<span class="callout-title">[^<]*</span>)<br ?/?>', r"\1", body)      # the title is its own line already
    body = re.sub(r'<pre data-plugin="([\w-]+)">',
                  r'<div class="plugin-note">\1: drawn by Obsidian, shown here as written</div><pre>', body)
    body = re.sub(r"<table>.*?</table>", fit_table, body, flags=re.S)
    body = re.sub(r'\s*<a href="#fnref[^"]*" class="footnote-backref">[^<]*</a>', "", body)   # no way back on paper
    title = html.escape(note.stem)
    page = f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title></head><body>{body}</body></html>"
    # WeasyPrint reads @font-face only when the same FontConfiguration is given to the
    # stylesheet and to write_pdf; without it the fonts in /app/fonts are never loaded.
    from weasyprint.text.fonts import FontConfiguration
    fonts = FontConfiguration()
    sheet = CSS(string=css(fonts_dir, text_size), font_config=fonts)
    HTML(string=page, base_url=str(note.parent)).write_pdf(str(out), stylesheets=[sheet], font_config=fonts)
    return used
