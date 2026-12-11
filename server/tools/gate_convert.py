"""Gate test for switching a sent note between PDF and notebook.

It answers the three things only a real reMarkable can answer:
  1. Does the reMarkable accept a notebook with typed text that was made on the server?
  2. Does text typed into it on the reMarkable come back readable?
  3. Can the server see a tag you set on the reMarkable, on a document or on a page inside it?

Run inside the server's container:

  python /app/tools/gate_convert.py make            make "rMObsidian gate" in the reMarkable folder Obsidian
  python /app/tools/gate_convert.py read            print its text, its tags and whether it has ink
  python /app/tools/gate_convert.py tags "<path>"   print the tags of any reMarkable document
  python /app/tools/gate_convert.py clean           remove the gate notebook

Nothing else on the reMarkable or in the vault is touched.
"""
import io
import json
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

sys.path.insert(0, "/app")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rm_writeback                    # noqa: E402
import rmobsidian_server as svc       # noqa: E402

NAME = "rMObsidian gate"
FOLDER = "Obsidian"
SAMPLE = """# Gate test
This notebook was made on the server.
A line with **bold** and *italic* words.
## A list
- first item
- second item
- [ ] a box to tick
[table 1: edit it in Obsidian]
Type a new line below this one on the reMarkable."""

# A notebook's description as reMarkable software 3.29 writes it for a new one-page notebook.
CONTENT = {
    "coverPageNumber": -1, "customZoomCenterX": 0, "customZoomCenterY": 936,
    "customZoomOrientation": "portrait", "customZoomPageHeight": 1872, "customZoomPageWidth": 1404,
    "customZoomScale": 1, "documentMetadata": {}, "extraMetadata": {}, "fileType": "notebook",
    "fontName": "", "formatVersion": 2, "lineHeight": 100, "orientation": "portrait", "pageCount": 1,
    "pageTags": [], "sizeInBytes": "0", "tags": [], "textAlignment": "justify", "textScale": 1,
    "zoomMode": "bestFit",
}


def build(markdown, tags=()):
    """A notebook with one page of typed text, as the bytes of an .rmdoc archive."""
    doc_id, page_id, author = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    now = str(int(time.time() * 1000))
    svc.STYLE_EXTRA.clear(); svc.STYLE_RAW.clear()
    blocks = rm_writeback.blank_page(svc.RM, author)
    rm_writeback.apply_text(blocks, markdown, author, svc.STYLE_RAW, svc.RM, "")
    page = io.BytesIO()
    svc.RM["ss"].write_blocks(page, blocks)
    content = dict(CONTENT)
    content["cPages"] = {
        "lastOpened": {"timestamp": "0:0", "value": ""},
        "original": {"timestamp": "0:0", "value": -1},
        "pages": [{"id": page_id, "idx": {"timestamp": "1:2", "value": "ba"}, "modifed": now,
                   "template": {"timestamp": "1:2", "value": "Blank"}}],
        "uuids": [{"first": author, "second": 1}],
    }
    content["tags"] = [{"name": t, "timestamp": int(now)} for t in tags]
    content["sizeInBytes"] = str(len(page.getvalue()))
    metadata = {"createdTime": now, "lastModified": now, "lastOpened": "0", "lastOpenedPage": 0,
                "new": False, "parent": "", "pinned": False, "source": "", "type": "DocumentType",
                "visibleName": NAME}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{doc_id}.content", json.dumps(content, indent=4))
        z.writestr(f"{doc_id}.metadata", json.dumps(metadata, indent=4))
        z.writestr(f"{doc_id}/{page_id}.rm", page.getvalue())
    return out.getvalue()


def inspect(archive_bytes):
    """(markdown of every page, tags, has ink) for an .rmdoc archive."""
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as z:
        names = z.namelist()
        content = json.loads(z.read(next(n for n in names if n.endswith(".content"))))
        doc_id = next(n for n in names if n.endswith(".content"))[:-len(".content")]
        texts, ink = [], False
        for page_id, _ in svc.page_order(content):
            name = f"{doc_id}/{page_id}.rm"
            if name not in names:
                texts.append("")
                continue
            svc.STYLE_EXTRA.clear(); svc.STYLE_RAW.clear()
            tree = svc.RM["read_tree"](io.BytesIO(z.read(name)))
            texts.append(svc.text_to_markdown(tree.root_text) if tree.root_text is not None else "")
            ink = ink or svc.has_ink(tree.root)
    order = [pid for pid, _ in svc.page_order(content)]
    tags = [t.get("name") for t in content.get("tags") or []]
    # tags set inside a document belong to a page; shown here as "name (page N)"
    for t in content.get("pageTags") or []:
        page = order.index(t.get("pageId")) + 1 if t.get("pageId") in order else "?"
        tags.append(f"{t.get('name')} (page {page})")
    return texts, tags, ink


def fetch(path):
    svc.list_remarkable()
    node = svc.REMARKABLE["docs"].get(path)
    if node is None:
        sys.exit(f'There is no document "{path}" on the reMarkable (as the server sees it). '
                 "Sync the reMarkable and try again.")
    with tempfile.TemporaryDirectory() as tmp:
        svc.rmapi(["get", "--id", node["id"]], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            sys.exit("the download produced no .rmdoc file")
        return archive.read_bytes()


def main():
    svc.setup()
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    path = f"{FOLDER}/{NAME}"
    if what == "selftest":               # no reMarkable needed: build it, read it back
        texts, tags, ink = inspect(build(SAMPLE, tags=["Edit"]))
        print("text comes back unchanged:", texts == [SAMPLE], "| tags:", tags, "| ink:", ink)
    elif what == "make":
        svc.list_remarkable()
        if path in svc.REMARKABLE["docs"]:
            sys.exit(f'"{path}" is already on the reMarkable. Run "clean" first.')
        svc.remarkable_dir(FOLDER)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / f"{NAME}.rmdoc"
            file.write_bytes(build(SAMPLE, tags=["Edit"]))
            svc.rmapi(["put", str(file), "/" + FOLDER])
        print(f'Made "{path}". Sync the reMarkable and open it.')
    elif what == "read":
        texts, tags, ink = inspect(fetch(path))
        print("TAGS:", ", ".join(tags) if tags else "(none)")
        print("INK:", "yes" if ink else "no")
        for k, text in enumerate(texts, 1):
            print(f"--- page {k} ---")
            print(text)
        print("---")
        same = texts[:1] == [SAMPLE]
        print("The text is exactly what the server sent." if same else "The text differs from what the server sent "
              "(expected after you typed on the reMarkable).")
    elif what == "tags" and len(sys.argv) > 2:
        _, tags, _ = inspect(fetch(sys.argv[2].strip("/")))
        print("TAGS:", ", ".join(tags) if tags else "(none)")
    elif what == "clean":
        svc.list_remarkable()
        if path in svc.REMARKABLE["docs"]:
            svc.rmapi(["rm", "/" + path])
            print(f'Removed "{path}".')
        else:
            print("Nothing to remove.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
