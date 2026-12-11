"""Gate test B helper: append one line of text to a page, the way another device would.

Usage: python gate_edit.py <page.rm> <out.rm> "text to add"

The new text is written as a separate author (a new id in the page's author list),
so its character ids can never collide with ones the reMarkable makes later. Everything
else in the file, including firmware 3.29's style details, is written back unchanged.
"""
import enum, io, logging, sys, uuid
logging.disable(logging.WARNING)
import rmscene.scene_stream as ss
from rmscene import scene_items as si
from rmscene.tagged_block_common import CrdtId, LwwValue
from rmscene.crdt_sequence import CrdtSequenceItem

codes = {m.name: m.value for m in si.ParagraphStyle}
codes.update({f"C{i}": i for i in range(8, 32)})
si.ParagraphStyle = enum.IntEnum("ParagraphStyle", codes)
EXTRA = {}

def read_format(stream):
    cid = stream.data.read_crdt_id(); ts = stream.read_id(1)
    with stream.read_subblock(2) as b:
        stream.data.read_uint8(); code = stream.data.read_uint8()
        ex = stream.data.read_bytes(b.size - 2) if b.size > 2 else b""
    if ex:
        EXTRA[(cid.part1, cid.part2)] = ex
    return cid, LwwValue(ts, si.ParagraphStyle(code))

def write_format(cid, value, writer):
    writer.data.write_crdt_id(cid); writer.write_id(1, value.timestamp)
    with writer.write_subblock(2):
        writer.data.write_uint8(17); writer.data.write_uint8(int(value.value))
        writer.data.write_bytes(EXTRA.get((cid.part1, cid.part2), b""))

ss.text_format_from_stream, ss.text_format_to_stream = read_format, write_format

src, dst, text = sys.argv[1], sys.argv[2], sys.argv[3]
blocks = list(ss.read_blocks(io.BytesIO(open(src, "rb").read())))
authors = next(b for b in blocks if isinstance(b, ss.AuthorIdsBlock))
author = max(authors.author_uuids) + 1
authors.author_uuids[author] = uuid.uuid4()
root = next((b for b in blocks if isinstance(b, ss.RootTextBlock)), None)
if root is None:
    sys.exit("This page has no typed text; pick a page with text for the test.")
items = list(root.value.items.sequence_items())
live = [i for i in items if isinstance(i.value, str) and i.value]
last = live[-1]
last_char = CrdtId(last.item_id.part1, last.item_id.part2 + len(last.value) - 1)
new = CrdtSequenceItem(item_id=CrdtId(author, 1), left_id=last_char, right_id=CrdtId(0, 0),
                       deleted_length=0, value="\n" + text)
root.value.items.add(new)
out = io.BytesIO()
ss.write_blocks(out, blocks)
open(dst, "wb").write(out.getvalue())
print(f"added {len(text)} characters as author {author}; wrote {dst}")
