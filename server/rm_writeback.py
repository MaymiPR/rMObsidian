"""Write-back: put text edited in Obsidian into a reMarkable page (.rm, format v6).

Only the page's typed-text layer changes. Ink, layers, templates and everything else in
the file are written back exactly as read (proven byte for byte in gate test A).

How the reMarkable stores typed text (rmscene's RootTextBlock): a sequence of text items,
each a run of characters with consecutive ids; deleted characters stay as "tombstone"
items (empty value, deleted_length = n). Paragraph styles are keyed by the id of the
newline that starts the paragraph (the first paragraph uses id 0:0). We change text the
same way the reMarkable does: keep every unchanged character and its id, turn removed
characters into tombstones (splitting items exactly like the reMarkable's own files do), and
add new characters as a separate author, so ids can never clash with the reMarkable's.
"""

import difflib
import re
import uuid

END = None  # set by setup(): rmscene's CrdtId(0, 0)

# Markdown line -> reMarkable style. Extra bytes (firmware 3.29, measured): lists carry
# field 2 = 3 and field 3 = kind * 16 + indent; Subheading 1 carries field 2 = 2, field 3 = 3.
LIST_KIND = {"bullet": 0, "check": 1, "number": 2}
LINE = re.compile(r"^(?P<indent>[\t ]*)(?:(?P<h>#{1,3}) |(?P<check>- \[(?P<tick>[ xX])\] )|(?P<bullet>[-*+] )|(?P<number>\d+[.)] ))?(?P<text>.*)$")


def extra_bytes(fields):
    if not fields:
        return b""
    out = b""
    for field, value in fields:
        out += bytes([(field << 4) | 4]) if value > 255 or field == 3 else bytes([(field << 4) | 1])
        out += value.to_bytes(4 if field == 3 else 1, "little")
    return out


def list_extra(kind, indent):
    return extra_bytes([(2, 3), (3, LIST_KIND[kind] * 16 + indent)]) if indent else b""


SUBHEADING_1 = extra_bytes([(2, 2), (3, 3)])


def strip_inline(text):
    """Remove Markdown bold/italic markers (used to match checklist items by their words)."""
    return re.sub(r"(\*\*\*|\*\*|\*)(.+?)\1", r"\2", text)


# Bold and italic on the reMarkable are codes inside the text, each taking one id like a
# character (rmscene reads them as ints): 1 bold on, 2 bold off, 3 italic on, 4 italic off.
# Here each code is a private-use character, so the text diff treats it like a letter.
BOLD_ON, BOLD_OFF, ITALIC_ON, ITALIC_OFF = 1, 2, 3, 4
CODE_BASE = 0xE000


def code_char(code):
    return chr(CODE_BASE + code)


def char_code(ch):
    n = ord(ch) - CODE_BASE
    return n if 0 < n < 256 else None


INLINE = re.compile(r"(\*\*\*|___|\*\*|__|\*|_)(?=\S)(.+?)(?<=\S)\1")


def styled_chars(md, bold=False, italic=False):
    """Markdown bold/italic -> [(char, bold, italic)]. `_` only counts at word edges."""
    out, pos = [], 0
    for m in INLINE.finditer(md):
        mark = m.group(1)
        if mark[0] == "_" and ((m.start() > 0 and md[m.start() - 1].isalnum())
                               or (m.end() < len(md) and md[m.end()].isalnum())):
            continue
        if m.start() < pos:
            continue
        out += [(c, bold, italic) for c in md[pos:m.start()]]
        b = bold or len(mark) in (2, 3)
        i = italic or len(mark) in (1, 3)
        out += styled_chars(m.group(2), b, i)
        pos = m.end()
    out += [(c, bold, italic) for c in md[pos:]]
    return out


def defer_formatting(md, base):
    """The next step towards `md` from `base` (the reMarkable's text, as Markdown).

    The reMarkable applies a formatting code that arrives in a sync only to the letters it
    already has between that code and the next one (measured on 3.29): bold sent together
    with new text, or bold and italic switched on at the same spot, comes out plain. So
    changes go in steps, each sent once the reMarkable has the previous one:
      1. new text, plain (bold/italic markers left out of lines with new words)
      2. bold, with italic left out where it would sit right next to the bold
      3. everything as written
    Returns `md` itself when it can be sent as it is."""
    base_lines = base.split("\n")
    known = {strip_inline(LINE.match(l).group("text")).strip(): LINE.match(l).group("text")
             for l in base_lines}
    out, held = [], False
    for line in md.split("\n"):
        m = LINE.match(line)
        text = m.group("text")
        plain = strip_inline(text)
        if plain == text:
            out.append(line)
            continue
        if plain.strip() not in known:                    # step 1: new words
            out.append(line[:m.start("text")] + plain)
            held = True
            continue
        chars = styled_chars(text)
        before = styled_chars(known[plain.strip()])
        had_both = {k for k, (_, b, i) in enumerate(before) if b and i}
        needs = [k for k, (_, b, i) in enumerate(chars) if b and i and k not in had_both]
        if needs and len(chars) == len(before):           # step 2: bold before its italic
            bold_only = [(c, b, i and not (b and k in needs)) for k, (c, b, i) in enumerate(chars)]
            step = chars_to_md(bold_only)
            if step != known[plain.strip()]:
                out.append(line[:m.start("text")] + step)
                held = True
                continue
        out.append(line)
    return "\n".join(out) if held else md


def md_to_tokens(md):
    """One line of Markdown -> its text with the reMarkable's formatting codes, starting and
    ending as plain text."""
    out, bold, italic = [], False, False
    for ch, b, i in styled_chars(md) + [("", False, False)]:
        if italic and not i:
            out.append(code_char(ITALIC_OFF))
        if bold and not b:
            out.append(code_char(BOLD_OFF))
        if b and not bold:
            out.append(code_char(BOLD_ON))
        if i and not italic:
            out.append(code_char(ITALIC_ON))
        bold, italic = b, i
        out.append(ch)
    return "".join(out)


def tokens_state(tokens, bold=False, italic=False):
    """Apply the codes in `tokens`; returns [(char, bold, italic)] and the end state."""
    chars = []
    for ch in tokens:
        code = char_code(ch)
        if code == BOLD_ON:
            bold = True
        elif code == BOLD_OFF:
            bold = False
        elif code == ITALIC_ON:
            italic = True
        elif code == ITALIC_OFF:
            italic = False
        elif code is None:
            chars.append((ch, bold, italic))
    return chars, (bold, italic)


def chars_to_md(chars):
    """[(char, bold, italic)] -> Markdown, the same way the server writes page notes."""
    spans = []
    for ch, b, i in chars:
        if spans and spans[-1][1:] == [b, i]:
            spans[-1][0] += ch
        else:
            spans.append([ch, b, i])
    out = []
    for text, b, i in spans:
        core = text.strip()
        if not core:
            out.append(text)
            continue
        lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        mark = "***" if b and i else "**" if b else "*" if i else ""
        out.append(f"{lead}{mark}{core}{mark}{trail}")
    return "".join(out)


def indent_level(ws):
    tabs = ws.count("\t")
    spaces = len(ws.replace("\t", ""))
    return min(2, tabs + (spaces // 4 if spaces >= 4 else spaces // 2))


def check_extra(level, state):
    """Checkbox details (firmware 3.29, measured): field 3 = state * 256 + 16 + indent, where
    state 0 = unticked, 1 = ticked, 2 = "partly done" (some items below are ticked).
    A top-level box only carries details when it is partly done."""
    if level == 0 and state in (0, 1):
        return b""
    return extra_bytes([(2, 3), (3, state * 256 + LIST_KIND["check"] * 16 + level)])


def checklist_states(lines, base):
    """Apply the reMarkable's checklist rules to the ticks you set in Obsidian, and work out how
    the reMarkable stores each box. Measured on firmware 3.29 (state = field 3 >> 8):

      a box ticked on its own          ticked code (7 / 9), state 1
      a box ticked through a parent    unticked code (8),   state 3 (shown ticked, locked)
      a top box, all items below shown ticked  code 6, state 3 (shown ticked)
      a top box, some items below shown ticked code 6, state 2 ("partly done")
      anything else                    unticked code (6 / 8), state 0

    `base` is the reMarkable's current checklist ({(text, level): (ticked on its own, shown
    ticked)}), so boxes you didn't touch keep exactly how the reMarkable stored them.
    Ticking a box ticks everything below it (through it); unticking a box unticks
    everything below it."""
    checks = [i for i in lines if i.get("check")]

    def below(n):
        out = []
        for other in checks[n + 1:]:
            if other["level"] <= checks[n]["level"]:
                break
            out.append(other)
        return out

    def above(n):
        out, level = [], checks[n]["level"]
        for other in reversed(checks[:n]):
            if other["level"] < level:
                out.append(other)
                level = other["level"]
        return out

    # Which boxes are ticked on their own: unchanged boxes keep the reMarkable's answer,
    # boxes you ticked become ticked on their own, boxes you unticked are not.
    for item in checks:
        own, shown = base.get((item["text"], item["level"]), (False, False))
        if item["ticked"] == shown:
            item["explicit"], item["touched"] = own, False
        else:
            item["explicit"], item["touched"] = item["ticked"], True
    for n, item in enumerate(checks):
        if item["touched"]:
            for other in below(n):      # a ticked box ticks all below it, through it;
                other["explicit"] = False  # an unticked one unticks them
    # Work out what each box shows and how it is stored, deepest first for top boxes.
    for n, item in enumerate(checks):
        item["inherited"] = any(a["explicit"] for a in above(n))
    for n in reversed(range(len(checks))):
        item, kids = checks[n], below(n)
        shown_kids = [k["explicit"] or k["inherited"] or k.get("all_below") for k in kids]
        item["all_below"] = item["level"] == 0 and bool(kids) and all(shown_kids)
        if item["explicit"]:
            item["state"] = 1
        elif item["inherited"]:
            item["state"] = 3
        elif item["all_below"]:
            item["state"] = 3
        elif item["level"] == 0 and any(shown_kids):
            item["state"] = 2
        else:
            item["state"] = 0
        item["ticked"] = item["explicit"] or item["inherited"] or item["all_below"]


def parse_lines(md):
    out = []
    for line in md.split("\n"):
        m = LINE.match(line)
        level = indent_level(m.group("indent"))
        item = {"m": m, "level": level, "text": strip_inline(m.group("text")), "raw": m.group("text")}
        if m.group("check"):
            item.update(check=True, ticked=m.group("tick") in "xX")
        out.append(item)
    return out


def markdown_to_paragraphs(md, base=None):
    """Page-note text -> [(text, style code, extra bytes)], one per reMarkable paragraph.
    `base` is the reMarkable's current checklist (see checklist_states)."""
    lines = parse_lines(md)
    checklist_states(lines, base or {})
    paras = []
    for item in lines:
        m, level, text = item["m"], item["level"], item["raw"]
        if m.group("h"):
            n = len(m.group("h"))
            paras.append((text, 2 if n == 1 else 3, SUBHEADING_1 if n == 2 else b""))
        elif item.get("check"):
            if item["explicit"]:
                code = 9 if level else 7
            else:
                code = 8 if level else 6
            paras.append((text, code, check_extra(level, item["state"])))
        elif m.group("bullet"):
            paras.append((text, 5 if level else 4, list_extra("bullet", level)))
        elif m.group("number"):
            paras.append((text, 11 if level else 10, list_extra("number", level)))
        else:
            paras.append((m.group("indent") + text if not level else text, 1, b""))
    return paras


def visible_chars(root_text, rm):
    """[(char, id)] for the text in order: characters, and formatting codes as code_char();
    deleted characters left out."""
    seq = rm["CrdtSequence"](rm["expand_text_items"](root_text.items.sequence_items()))
    out = []
    for cid in seq:
        value = seq[cid]
        if isinstance(value, str) and value:
            out.append((value, cid))
        elif isinstance(value, int) and not isinstance(value, bool):
            out.append((code_char(value), cid))
    return out


def new_text(old_str, paras):
    """The page's new text with formatting codes. A line whose Markdown is the same as one
    of the reMarkable's paragraphs keeps that paragraph's codes exactly as stored; other lines
    get codes from their Markdown."""
    keep, state = {}, (False, False)
    for para in old_str.split("\n"):
        chars, end = tokens_state(para, *state)
        if state == (False, False) and end == (False, False):
            keep.setdefault(chars_to_md(chars), para)
        state = end
    return "\n".join(keep.get(md, None) or md_to_tokens(md) for md, _, _ in paras)


def max_clock(blocks, rm):
    """Largest id counter used anywhere in the page, so our ids and timestamps come after it."""
    best = 0
    for b in blocks:
        for value in vars(b).values():
            best = max(best, _scan(value, rm, 0))
    return best


def _scan(value, rm, depth):
    if depth > 6:
        return 0
    CrdtId = rm["CrdtId"]
    if isinstance(value, CrdtId):
        # 0xfffffffffffe / 0xffffffffffff are special anchors ("top"/"bottom" of the page),
        # not counters; counting them made our ids absurdly large.
        return value.part2 if value.part2 < 0xFFFFFFFF0000 else 0
    if isinstance(value, dict):
        return max([_scan(k, rm, depth + 1) for k in value] + [_scan(v, rm, depth + 1) for v in value.values()] + [0])
    if isinstance(value, (list, tuple)):
        return max([_scan(v, rm, depth + 1) for v in value] + [0])
    if hasattr(value, "__dict__") and not isinstance(value, type):
        return max([_scan(v, rm, depth + 1) for v in vars(value).values()] + [0])
    if hasattr(value, "sequence_items"):
        return max([_scan(i, rm, depth + 1) for i in value.sequence_items()] + [0])
    return 0


def _tokens(text):
    """Line contents and the newlines between them, as separate tokens, so a line keeps
    matching even when a line is added after it."""
    return [t for t in re.split(r"(\n)", text)]


def flat_opcodes(old, new):
    """Character edits from `old` to `new`, worked out line by line: unchanged lines are
    kept, an edited line keeps the characters that stayed, and added or removed lines are
    whole insertions or deletions (no mixing of characters between different lines)."""
    a, b = _tokens(old), _tokens(new)
    pos_a = [0]
    for t in a:
        pos_a.append(pos_a[-1] + len(t))
    pos_b = [0]
    for t in b:
        pos_b.append(pos_b[-1] + len(t))
    ops = []

    def edit(i, j):
        oa, ob = pos_a[i], pos_b[j]
        for t, x1, x2, y1, y2 in difflib.SequenceMatcher(None, a[i], b[j], autojunk=False).get_opcodes():
            ops.append((t, oa + x1, oa + x2, ob + y1, ob + y2))

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            ops.append(("equal", pos_a[i1], pos_a[i2], pos_b[j1], pos_b[j2]))
            continue
        if tag != "replace":
            ops.append((tag, pos_a[i1], pos_a[i2], pos_b[j1], pos_b[j2]))
            continue
        # Pair the changed lines in order: a line counts as an edit of another when at
        # least half of it is the same (most pairs win); the rest are added or removed.
        n, m = i2 - i1, j2 - j1
        sim = [[difflib.SequenceMatcher(None, a[i1 + x], b[j1 + y], autojunk=False).ratio() >= 0.5
                for y in range(m)] for x in range(n)]
        best = [[0] * (m + 1) for _ in range(n + 1)]
        for x in range(n - 1, -1, -1):
            for y in range(m - 1, -1, -1):
                best[x][y] = max(best[x + 1][y], best[x][y + 1],
                                 best[x + 1][y + 1] + 1 if sim[x][y] else 0)
        x = y = 0
        while x < n or y < m:
            if x < n and y < m and sim[x][y] and best[x][y] == best[x + 1][y + 1] + 1:
                edit(i1 + x, j1 + y)
                x, y = x + 1, y + 1
            elif x < n and (y == m or best[x][y] == best[x + 1][y]):
                ops.append(("delete", pos_a[i1 + x], pos_a[i1 + x + 1], pos_b[j1 + y], pos_b[j1 + y]))
                x += 1
            else:
                ops.append(("insert", pos_a[i1 + x], pos_a[i1 + x], pos_b[j1 + y], pos_b[j1 + y + 1]))
                y += 1
    return ops


def remarkable_checklist(root_text, style_raw, rm):
    """{(text, level): (ticked on its own, shown ticked)} for the page's checkboxes now."""
    out = {}
    for para in rm["TextDocument"].from_scene_item(root_text).contents:
        code = int(para.style.value)
        if code not in (6, 7, 8, 9):
            continue
        raw = style_raw.get((para.start_id.part1, para.start_id.part2), b"")
        field3 = int.from_bytes(raw[3:7], "little") if len(raw) >= 7 else 0
        level, state = field3 & 0x0F, (field3 >> 8) & 0xFF
        own = code in (7, 9)
        out[(strip_inline(str(para)), level)] = (own, own or bool(state & 1))
    return out


def apply_text(blocks, md, author_uuid, style_raw, rm, base_md=None, text_area=(-370.0, 234.0, 740.0)):
    """Change the page's typed text to match `md`. Returns a short summary, or None if
    nothing needed to change. `style_raw` maps paragraph ids to the 3.29 extra bytes
    (read and written by the server's patched rmscene reader/writer)."""
    ss, si = rm["ss"], rm["si"]
    CrdtId, LwwValue, Item = rm["CrdtId"], rm["LwwValue"], rm["CrdtSequenceItem"]
    end = CrdtId(0, 0)
    root_block = next((b for b in blocks if isinstance(b, ss.RootTextBlock)), None)
    created = False
    if root_block is None:
        if not md.strip():
            return None
        # A page with only ink (or nothing) has no text area yet: add one the way the reMarkable
        # does, between the scene-tree blocks and the tree nodes, with the Move's margins.
        root_block = ss.RootTextBlock(block_id=CrdtId(0, 0), value=si.Text(
            items=rm["CrdtSequence"]([]), styles={}, pos_x=text_area[0], pos_y=text_area[1],
            width=text_area[2]))
        at = max((k + 1 for k, b in enumerate(blocks)
                  if isinstance(b, (ss.SceneTreeBlock, ss.SceneInfo, ss.PageInfoBlock, ss.MigrationInfoBlock))),
                 default=0)
        blocks.insert(at, root_block)
        created = True
    text = root_block.value

    old = visible_chars(text, rm)
    old_str = "".join(c for c, _ in old)
    paras = markdown_to_paragraphs(md, remarkable_checklist(text, style_raw, rm))
    new_str = new_text(old_str, paras)

    # Our author: reuse its number if this page already has it, else add one.
    authors = next(b for b in blocks if isinstance(b, ss.AuthorIdsBlock))
    me = next((n for n, u in authors.author_uuids.items() if str(u) == author_uuid), None)
    if me is None:
        me = max(authors.author_uuids) + 1
        authors.author_uuids[me] = uuid.UUID(author_uuid)
    # Ids of a run of text are its first id plus the position in the run, so the highest
    # id in use is the last character of a run, not its first (counting only first ids
    # reused ids from the previous edit, which made the reMarkable put text at the end).
    last_char = 0
    for ch in rm["expand_text_items"](text.items.sequence_items()):
        if ch.item_id.part2 < 0xFFFFFFFF0000:
            last_char = max(last_char, ch.item_id.part2)
    clock = [max(max_clock(blocks, rm), last_char) + 1]

    def tick(n=1):
        start = clock[0]
        clock[0] += n
        return start

    ops = flat_opcodes(old_str, new_str)
    deleted = set()
    for tag, i1, i2, j1, j2 in ops:
        if tag in ("delete", "replace"):
            deleted.update(cid for _, cid in old[i1:i2])

    def kept_before(i):
        while i > 0:
            i -= 1
            if old[i][1] not in deleted:
                return old[i][1]
        return end

    def kept_from(i):
        while i < len(old):
            if old[i][1] not in deleted:
                return old[i][1]
            i += 1
        return end

    # New text attaches to the nearest characters that stay (never to removed ones), and
    # pieces of new text that land in the same gap become one run, in order.
    pieces, new_ids = [], []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            new_ids.extend(("old", cid) for _, cid in old[i1:i2])
            continue
        if tag in ("insert", "replace"):
            left, right = kept_before(i1), kept_from(i2)
            if pieces and (pieces[-1][0], pieces[-1][1]) == (left, right) and pieces[-1][3] == len(new_ids) - pieces[-1][4]:
                pieces[-1][2] += new_str[j1:j2]
            else:
                pieces.append([left, right, new_str[j1:j2], len(new_ids), 0])
            pieces[-1][4] = len(new_ids) + (j2 - j1) - pieces[-1][3]
            new_ids.extend(("new", len(pieces) - 1) for _ in range(j2 - j1))
    inserts, run_start, groups = [], [], []
    for left, right, chunk, _, _ in pieces:
        start = tick(len(chunk))
        run_start.append(start)
        # Letters in a row are one item; each formatting code is an item of its own. Each
        # item follows the one before it, all before the same right neighbour.
        group, k, prev = [], 0, left
        for seg in re.findall("[\ue001-\ue0ff]|[^\ue001-\ue0ff]+", chunk):
            code = char_code(seg) if len(seg) == 1 else None
            item = Item(CrdtId(me, start + k), prev, right, 0, code if code is not None else seg)
            group.append(item)
            k += len(seg)
            prev = CrdtId(me, start + k - 1)
        inserts.extend(group)
        if group:
            groups.append(group)
    offsets = {}
    resolved = []
    for kind, ref in new_ids:
        if kind == "old":
            resolved.append(ref)
        else:
            k = offsets.get(ref, 0)
            offsets[ref] = k + 1
            resolved.append(CrdtId(me, run_start[ref] + k))
    new_ids = resolved

    changed_text = bool(deleted or inserts)
    # The reMarkable only links text to the edges of items: every left id must be the last
    # character of an item and every right id the first (its own files always look like
    # that, and it put text linked to the middle of an item at the end of the page). So
    # existing items are split wherever new text attaches.
    must_start = set()
    for new_item in (g[0] for g in groups):
        if new_item.left_id != end:
            must_start.add(CrdtId(new_item.left_id.part1, new_item.left_id.part2 + 1))
        if new_item.right_id != end:
            must_start.add(new_item.right_id)
    if changed_text:
        items = []
        for item in text.items.sequence_items():
            if isinstance(item.value, int) and not item.deleted_length and item.item_id in deleted:
                items.append(Item(item.item_id, item.left_id, item.right_id, 1, ""))
                continue
            if not isinstance(item.value, str) or not item.value or item.deleted_length:
                items.append(item)
                continue
            run, run_start, left = "", None, item.left_id
            first = item.item_id.part2
            pieces = []
            for k, ch in enumerate(item.value):
                cid = CrdtId(item.item_id.part1, first + k)
                state = cid in deleted
                if pieces and pieces[-1][0] == state and cid not in must_start:
                    pieces[-1][2] += ch
                else:
                    pieces.append([state, cid, ch])
            for state, cid, chars in pieces:
                if state:
                    items.append(Item(cid, left, item.right_id, len(chars), ""))
                else:
                    items.append(Item(cid, left, item.right_id, 0, chars))
                left = CrdtId(cid.part1, cid.part2 + len(chars) - 1)
            if len(pieces) == 1 and not pieces[0][0]:
                items[-1] = item  # untouched item: keep the original object as is
        # The reMarkable stores runs in reading order and reads them back in file order (in its
        # own files every run sits exactly where it appears on the page), so each new run is
        # placed in the list right after the run that ends with the character it follows.
        def last_id(it):
            n = it.deleted_length or (len(it.value) if isinstance(it.value, str) else 1)
            return CrdtId(it.item_id.part1, it.item_id.part2 + n - 1)

        ordered = list(items)
        for group in groups:
            first = group[0]
            if first.left_id == end:
                at = 0
            else:
                at = next(k for k, it in enumerate(ordered) if last_id(it) == first.left_id) + 1
            # after any runs already placed in this same gap
            while at < len(ordered) and ordered[at] in inserts:
                at += 1
            ordered[at:at] = group
        text.items = rm["CrdtSequence"](ordered)

    # Paragraph styles: paragraph 0 is keyed by 0:0, the others by the newline before them.
    keys = [end] + [cid for ch, cid in zip(new_str, new_ids) if ch == "\n"]
    restyled = 0
    for key, (_, code, raw) in zip(keys, paras):
        k = (key.part1, key.part2)
        current = text.styles.get(key)
        same = current is not None and int(current.value) == code and style_raw.get(k, b"") == raw
        if same:
            continue
        text.styles[key] = LwwValue(CrdtId(me, tick()), si.ParagraphStyle(code))
        if raw:
            style_raw[k] = raw
        else:
            style_raw.pop(k, None)
        restyled += 1

    if not changed_text and not restyled:
        return None
    info = next((b for b in blocks if isinstance(b, ss.PageInfoBlock)), None)
    if info is not None:  # the reMarkable keeps a count of the page's text; keep it right
        plain = "".join(c for c in new_str if char_code(c) is None)
        info.text_chars_count = len(plain) + 1
        info.text_lines_count = plain.count("\n") + 1
    added = sum(len(i.value) for i in inserts if isinstance(i.value, str))
    if created:
        return f"text area added, {added} characters, {restyled} styles set"
    return f"{len(deleted)} characters removed, {added} added, {restyled} styles set"


def blank_page(rm, author_uuid, paper_size=(820, 1458)):
    """Blocks for a new, empty page (no ink, no text), like a page the reMarkable just made:
    one layer, "Layer 1", and the page size the Move stores (820 x 1458, measured)."""
    ss, si = rm["ss"], rm["si"]
    CrdtId, LwwValue = rm["CrdtId"], rm["LwwValue"]
    blocks = [b for b in ss.simple_text_document(" ", author_uuid=uuid.UUID(author_uuid))
              if not isinstance(b, ss.RootTextBlock)]
    info = ss.SceneInfo(current_layer=LwwValue(CrdtId(0, 0), CrdtId(0, 11)),
                        background_visible=LwwValue(CrdtId(0, 0), True),
                        root_document_visible=LwwValue(CrdtId(0, 0), True),
                        paper_size=paper_size)
    at = next(k for k, b in enumerate(blocks) if isinstance(b, ss.PageInfoBlock)) + 1
    blocks.insert(at, info)
    for b in blocks:
        if isinstance(b, ss.PageInfoBlock):
            b.text_chars_count, b.text_lines_count = 0, 0
    return blocks
