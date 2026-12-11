"""A sent note as an editable reMarkable notebook, and back.

A reMarkable notebook's typed text can hold headings, lists, check boxes, bold and italic. A
note can hold much more: tables, images, embedded notes, code, callouts, maths. So a note
is split into pieces, one per reMarkable line:

  a text line      goes to the reMarkable as it is (links, tags and inline code stay as the
                   characters you typed in Obsidian)
  anything else    is one stand-in line, e.g. "{table 1: shown in the PDF, edit it in Obsidian}"

When the text comes back, only the lines that changed on the reMarkable are changed in the
note. Every other line, and every table, image and code block, is put back exactly as it
was. A stand-in that was deleted on the reMarkable does not delete what it stood for.

Nothing here talks to the reMarkable; the server does that.
"""
import difflib
import re

FRONT_MATTER = re.compile(r"\A---\n.*?\n---[ \t]*(?:\n|\Z)", re.S)
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
QUOTE = re.compile(r"^\s*>")
CALLOUT = re.compile(r"^\s*>\s*\[![\w-]+\]")
EMBED_ONLY = re.compile(r"^\s*!\[\[([^\]|#]+)[^\]]*\]\]\s*$")
IMAGE_ONLY = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")
RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
HTML = re.compile(r"^\s*</?[A-Za-z][^>]*>")
FOOTNOTE = re.compile(r"^\[\^[^\]]+\]:")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp")
STAND_IN = re.compile(r"^\{([a-z][a-z ]*) (\d+): shown in the PDF, edit it in Obsidian\}$")


def stand_in(kind, number):
    return f"{{{kind} {number}: shown in the PDF, edit it in Obsidian}}"


def split(md):
    """(front matter, pieces, ends with a line break). A piece is {"kind", "lines", "reMarkable"}:
    kind "text" is one line of the note; any other kind is a block the reMarkable cannot show,
    with the stand-in line that goes in its place."""
    m = FRONT_MATTER.match(md)
    front = m.group(0) if m else ""
    body = md[len(front):]
    trailing = body.endswith("\n")
    lines = body[:-1].split("\n") if trailing else body.split("\n")
    pieces, counts = [], {}

    def block(kind, chunk):
        counts[kind] = counts.get(kind, 0) + 1
        pieces.append({"kind": kind, "lines": chunk, "remarkable": stand_in(kind, counts[kind])})

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = FENCE.match(line)
        if fence:
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith(fence.group(1)):
                j += 1
            block("code", lines[i:j + 1])
            i = j + 1
        elif line.strip().startswith("$$"):
            j = i
            if not (line.strip().endswith("$$") and len(line.strip()) > 2):
                j = i + 1
                while j < len(lines) and not lines[j].strip().endswith("$$"):
                    j += 1
            block("maths", lines[i:j + 1])
            i = j + 1
        elif line.strip().startswith("%%"):
            j = i
            if line.strip().count("%%") < 2:
                j = i + 1
                while j < len(lines) and "%%" not in lines[j]:
                    j += 1
            block("comment", lines[i:j + 1])
            i = j + 1
        elif QUOTE.match(line):
            j = i
            while j < len(lines) and QUOTE.match(lines[j]):
                j += 1
            block("callout" if CALLOUT.match(line) else "quote", lines[i:j])
            i = j
        elif TABLE_ROW.match(line) and i + 1 < len(lines) and TABLE_ROW.match(lines[i + 1]):
            j = i
            while j < len(lines) and TABLE_ROW.match(lines[j]):
                j += 1
            block("table", lines[i:j])
            i = j
        elif EMBED_ONLY.match(line):
            target = EMBED_ONLY.match(line).group(1).strip().lower()
            block("image" if target.endswith(IMAGE_EXT) else "embedded note", [line])
            i += 1
        elif IMAGE_ONLY.match(line):
            block("image", [line])
            i += 1
        elif RULE.match(line):
            block("rule", [line])
            i += 1
        elif FOOTNOTE.match(line):
            block("footnote", [line])
            i += 1
        elif HTML.match(line):
            block("html", [line])
            i += 1
        else:
            pieces.append({"kind": "text", "lines": [line], "remarkable": line})
            i += 1
    return front, pieces, trailing


def remarkable_text(md):
    """The note as the Markdown that goes into the reMarkable's text, one line per piece."""
    _, pieces, _ = split(md)
    return "\n".join(p["remarkable"] for p in pieces)


def key(line):
    """A line without its bold and italic marks."""
    return re.sub(r"\*+", "", line).rstrip()


def edited_line(before, now, fresh):
    """Did the reMarkable's user change this line? `before` is the line as the reMarkable had it at
    the last look, `now` as it has it at this one; both hold the same words or this is not
    asked. `fresh` means the server wrote the page since then: the reMarkable takes bold and
    italic a step after the words and can drop them, so marks that merely went missing are
    the reMarkable's doing and not an edit. Marks that were added always are."""
    if before.rstrip() == now.rstrip():
        return False
    if fresh and now.count("*") < before.count("*"):
        return False
    return True


def merge(md, shown, edited, fresh=True):
    """The note after an edit on the reMarkable.

    md      the note as it is in the vault
    shown   the reMarkable's text for that note at the last look, one line per piece
    edited  the text read from the reMarkable now
    fresh   see edited_line()

    Only lines that were changed on the reMarkable change in the note; every other line, and
    every block behind a stand-in, is put back exactly as it was. Returns the new note
    text, or None if nothing was edited."""
    front, pieces, trailing = split(md)
    shown_lines = shown.split("\n") if shown else []
    new_lines = edited.split("\n") if edited else []
    if len(shown_lines) != len(pieces):
        raise ValueError(f"the note has {len(pieces)} pieces but the reMarkable page was built from {len(shown_lines)} lines")
    a = [key(x) for x in shown_lines]
    b = [key(x) for x in new_lines]

    blocks = {p["remarkable"]: p for p in pieces if p["kind"] != "text"}
    present = {x.strip() for x in new_lines if x.strip() in blocks}
    placed = set()
    out = []
    changed = False

    def original(piece):
        if piece["kind"] != "text":
            if piece["remarkable"] in placed:
                return
            placed.add(piece["remarkable"])
        out.extend(piece["lines"])

    def from_remarkable(line):
        name = line.strip()
        if name in blocks:                # a stand-in that was moved: the block moves with it
            original(blocks[name])
        elif STAND_IN.match(name):
            pass                          # a stand-in for something this note does not have
        else:
            out.append(line)

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":                # the same words; the marks may still have been edited
            for k in range(i2 - i1):
                piece, before, now = pieces[i1 + k], shown_lines[i1 + k], new_lines[j1 + k]
                if piece["kind"] == "text" and edited_line(before, now, fresh):
                    out.append(now)
                    changed = True
                else:
                    original(piece)
            continue
        changed = True
        for line in new_lines[j1:j2]:     # empty for a plain deletion
            from_remarkable(line)
        for p in pieces[i1:i2]:           # what was there before
            if p["kind"] != "text" and p["remarkable"] not in present:
                original(p)               # its stand-in is gone from the reMarkable: keep the block
    if not changed:
        return None
    body = "\n".join(out)
    return front + body + ("\n" if trailing and body else "")
