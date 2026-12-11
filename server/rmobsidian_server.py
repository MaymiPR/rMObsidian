#!/usr/bin/env python3
"""rMObsidian Server, Flow 1: reMarkable notebooks into the Obsidian vault.

Every INTERVAL_SECONDS it:
  1. lists the reMarkable's files on rmfakecloud with rmapi,
  2. updates the folder checklist in the vault note "reMarkable/Sync settings.md",
  3. downloads notebooks in ticked folders that changed since the last run,
  4. turns each page into a note: typed text as formatted Markdown, ink as an SVG drawn
     on white with the page's template underneath,
  5. keeps a cover note per notebook: your own notes on top, all pages below "## Pages".

It never deletes your notes. It only replaces what it made itself: page notes, page
images, and the page list under "## Pages" on the cover.
"""

import difflib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

import io
import uuid

import rm_templates
import rm_text
import rm_ink
import rm_writeback
import rm_convert
from datetime import datetime
from pathlib import Path

VAULT = Path(os.environ.get("VAULT_DIR", "/vault"))
IMPORT_DIR = os.environ.get("IMPORT_DIR", "reMarkable")
SETTINGS_NOTE = os.environ.get("SETTINGS_NOTE", f"{IMPORT_DIR}/Sync settings.md")
STATE_FILE = Path(os.environ.get("STATE_FILE", "/state/state.json"))
INTERVAL = int(os.environ.get("INTERVAL_SECONDS", "120"))
KUMA_PUSH_URL = os.environ.get("KUMA_PUSH_URL", "")
# An Uptime Kuma push monitor expects a heartbeat now and then, not every few seconds:
# push after a good run at most this often (set the monitor's heartbeat interval longer).
KUMA_PUSH_EVERY = float(os.environ.get("KUMA_PUSH_EVERY_SECONDS", "60"))
_last_push = [0.0]


def kuma_push():
    if KUMA_PUSH_URL and time.time() - _last_push[0] >= KUMA_PUSH_EVERY:
        try:
            urllib.request.urlopen(KUMA_PUSH_URL, timeout=10).close()
            _last_push[0] = time.time()
        except OSError as e:
            log(f"Uptime Kuma push failed: {e}")
DIR_PAUSE = float(os.environ.get("DIR_PAUSE_SECONDS", "3"))
# Page size in the reMarkable's drawing units (226 per inch). Defaults: Paper Pro Move,
# 954 x 1696 px at 264 ppi = 3.61 x 6.42 in = 817 x 1452 units (measured: 816 wide).
PAGE_WIDTH = int(os.environ.get("PAGE_WIDTH", "817"))
PAGE_HEIGHT = int(os.environ.get("PAGE_HEIGHT", "1452"))
# Template canvas the reMarkable uses for page templates (Move: 814 x 1454, per the
# RemarkableCustomTemplates template-format docs), where its .template files live, and
# how strongly the template is drawn under the ink.
TEMPLATE_W = int(os.environ.get("TEMPLATE_WIDTH", "814"))
TEMPLATE_H = int(os.environ.get("TEMPLATE_HEIGHT", "1454"))
TEMPLATES = Path(os.environ.get("TEMPLATES_DIR", "/templates"))
TEMPLATE_OPACITY = float(os.environ.get("TEMPLATE_OPACITY", "0.3"))
# The hexagon templates have no .template file on firmware 3.29; the reMarkable draws them
# itself. Measured on the device by tracing 3 hexagons in a row: pointy-top hexagons,
# (side, x and y of one hexagon's centre) in page units.
HEXAGONS = {
    "P Hexagon small": (25.8, -189.65, 387.8),
    "P Hexagon medium": (51.6, -100.3, 594.6),
    "P Hexagon large": (65.0, 9.3, 598.0),
}
PAGES_HEADING = "## Pages"
# Seconds between writing new page images and the page notes that use them, and how long
# replaced images are kept before they are removed.
IMAGE_LEAD = float(os.environ.get("IMAGE_LEAD_SECONDS", "8"))
OLD_IMAGE_GRACE = float(os.environ.get("OLD_IMAGE_GRACE_SECONDS", "600"))
# Write-back (Obsidian -> reMarkable) is on only for these reMarkable folders and their subfolders,
# comma separated, e.g. "Writeback test". An edited page is sent once it has been
# unchanged for WRITEBACK_SETTLE seconds.
# "*" means every folder the server imports (all but the excluded ones above).
WRITEBACK_FOLDERS = [f.strip().strip("/") for f in os.environ.get("WRITEBACK_FOLDERS", "*").split(",") if f.strip()]
FORMAT_DELAY = float(os.environ.get("FORMAT_DELAY_SECONDS", "10"))  # see defer_formatting
WRITEBACK_SETTLE = float(os.environ.get("WRITEBACK_SETTLE", "3"))
# reMarkable folders that are never imported, so the two flows cannot loop.
EXCLUDED_TOP = {"Obsidian", "Kitchen"}
TOP_LEVEL = "(top level)"
VERSION = "1.0.0"
# The plugin's settings file and the server's status file, both inside the vault so LiveSync
# carries them. The plugin writes the first and only reads the second; the server does the
# opposite, so the two never write the same file.
SETTINGS_FILE = os.environ.get("SETTINGS_FILE", f"{IMPORT_DIR}/rMObsidian settings.json")
STATUS_FILE = os.environ.get("STATUS_FILE", f"{IMPORT_DIR}/rMObsidian status.json")
STATUS_EVERY = float(os.environ.get("STATUS_EVERY_SECONDS", "300"))   # heartbeat when nothing else changes
STATUS_LOG_EVERY = 20.0             # new log lines alone rewrite the status file at most this often
RECENT = __import__("collections").deque(maxlen=30)                  # the newest log lines

START = "%% remarkable:start %%"
END = "%% remarkable:end %%"
SEND_HEADING = "## Send to the reMarkable (Obsidian → reMarkable)"
BRING_HEADING = "## Bring into Obsidian (reMarkable → Obsidian)"
CHECK_RE = re.compile(r"^(\s*)- \[([ xX])\] (.+?)\s*$")
BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')

running = True


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    RECENT.append(line)
    print(line, flush=True)


def stop(*_):
    global running
    running = False
    log("Stopping after the current run.")


# ---------- small file helpers ----------

def ensure_dir(folder: Path):
    """Create missing folders one level at a time, pausing after each.

    The bridge's file watcher (Deno.watchFs) can miss a file written right after its
    folder is created (bridge README, "Filesystem watcher limitations"). The pause lets
    it start watching each new folder before anything is written inside it.
    """
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for f in reversed(missing):
        f.mkdir(exist_ok=True)
        time.sleep(DIR_PAUSE)


NEW_FILES = []  # files created in this run, written a second time at the end (see renudge)


def write_if_changed(path: Path, data):
    """Write only when content differs, so LiveSync doesn't re-upload unchanged files."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if path.exists() and path.read_bytes() == raw:
        return False
    ensure_dir(path.parent)
    if not path.exists():
        NEW_FILES.append(path)
    path.write_bytes(raw)
    return True


def renudge():
    """Write every file created in this run once more, a few seconds later.

    The bridge's file watcher sometimes misses brand-new files (its README describes
    this for files in new folders; we also saw it for a batch of new page notes). A second
    write is a plain change to a file in a folder it is already watching, which it does
    see; files it already has are simply unchanged for it."""
    if not NEW_FILES:
        return
    time.sleep(DIR_PAUSE)
    for path in NEW_FILES:
        try:
            path.write_bytes(path.read_bytes())
        except OSError:
            pass
    NEW_FILES.clear()


def safe_name(name):
    name = BAD_CHARS.sub("-", name).strip().strip(".")
    return name or "Untitled"


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"folders": {}, "notebooks": {}, "send_folders": {}, "sent": {}}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    tmp.replace(STATE_FILE)


# ---------- rmapi ----------

def rmapi(args, cwd=None, timeout=300):
    res = subprocess.run(["rmapi", "-ni", *args], cwd=cwd, capture_output=True,
                         text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"rmapi {' '.join(args)} failed: {res.stderr.strip()[-500:]}")
    return res.stdout


REMARKABLE = {"dirs": {""}, "docs": {}}


def list_remarkable():
    """Return (folders, notebooks). Folder paths use '/', '' is the top level."""
    out = rmapi(["-json", "find", "/"])
    start = re.search(r"^\[", out, re.M)
    nodes = json.loads(out[start.start():]) if start else []
    by_id = {n["id"]: n for n in nodes if n.get("id")}

    def folder_path(parent_id, seen=()):
        parts = []
        while parent_id and parent_id in by_id and parent_id not in seen:
            seen = (*seen, parent_id)
            parts.append(by_id[parent_id]["name"])
            parent_id = by_id[parent_id].get("parent", "")
        if parent_id == "trash":
            return None
        return "/".join(reversed(parts))

    # Every path on the reMarkable, excluded folders included (Flow 2 works in Obsidian/).
    REMARKABLE["dirs"], REMARKABLE["docs"] = {""}, {}
    for n in by_id.values():
        parent = folder_path(n.get("parent", ""))
        if parent is None or n.get("parent") == "trash" or n["id"] == "trash":
            continue
        path = f"{parent}/{n['name']}" if parent else n["name"]
        if n["type"] == "CollectionType":
            REMARKABLE["dirs"].add(path)
        else:
            REMARKABLE["docs"][path] = n

    folders, notebooks = set(), []
    for n in by_id.values():
        if n.get("parent") == "trash" or n["id"] == "trash":
            continue
        parent = folder_path(n.get("parent", ""))
        if parent is None:
            continue
        top = (parent.split("/")[0] if parent else n["name"])
        if n["type"] == "CollectionType":
            if top in EXCLUDED_TOP:
                continue
            folders.add(f"{parent}/{n['name']}" if parent else n["name"])
        elif n["type"] == "DocumentType":
            if parent and parent.split("/")[0] in EXCLUDED_TOP:
                continue
            notebooks.append({"id": n["id"], "name": n["name"], "folder": parent,
                              "stamp": f"{n.get('version')}|{n.get('modifiedClient')}",
                              "modified": n.get("modifiedClient", "")})
    return folders, notebooks


# ---------- the plugin's settings file, and the status file ----------

DEFAULT_SETTINGS = {
    "paused": False,
    "send": {},                         # vault folder -> true/false, only folders chosen by hand
    "import": {},                       # reMarkable folder -> true/false, likewise ("" = the top level)
    "pdf": {"textSize": "medium"},
    "notebooks": {"writeBack": True, "pageImages": True},
    "ink": {"bringBack": True},
    # What to do when a note was changed on the reMarkable and in Obsidian before the two could
    # sync. "ask": always keep both versions and let the plugin show them. The other three
    # join edits made in different places by themselves, and differ in what happens when
    # the same place was changed: "join" asks, "reMarkable" or "obsidian" lets that side win.
    "conflicts": {"mode": "ask"},
    # copyDeleted: what to do when the copy of a synced item is deleted (the document made
    #   from a note, or the notes made from a notebook): "keep" the original and stop
    #   syncing it, "restore" the copy, or "delete" the original too.
    # removal: "trash" (kept TRASH_DAYS days) or "permanent", which also needs agreed=true.
    "deletions": {"copyDeleted": "keep", "removal": "trash", "agreed": False},
    "requests": [],                     # things asked for from the plugin, each with an id
}
SETTINGS = {"file": False, "bad": None, "values": json.loads(json.dumps(DEFAULT_SETTINGS))}
STATUS = {"written": 0.0, "stable": None, "lines": 0}


def read_settings():
    """Load the plugin's settings file, if there is one. Unknown keys are ignored and missing
    ones take their default, so an older or newer plugin does no harm. A file that cannot be
    read keeps the last good settings (it may be half-synced)."""
    path = VAULT / SETTINGS_FILE
    if not path.is_file():
        if SETTINGS["file"]:
            log(f"{SETTINGS_FILE} is gone: back to the last settings it held")
        SETTINGS["file"] = False
        return
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except ValueError as e:
        if SETTINGS["bad"] != raw:
            log(f"{SETTINGS_FILE} cannot be read ({e}); keeping the last settings")
            SETTINGS["bad"] = raw
        return
    values = json.loads(json.dumps(DEFAULT_SETTINGS))
    values["paused"] = data.get("paused") is True
    for kind in ("send", "import"):
        got = data.get(kind)
        if isinstance(got, dict):
            values[kind] = {str(k).strip("/"): v for k, v in got.items() if isinstance(v, bool)}
    size = (data.get("pdf") or {}).get("textSize") if isinstance(data.get("pdf"), dict) else None
    if size in ("small", "medium", "large"):
        values["pdf"]["textSize"] = size
    if isinstance(data.get("conflicts"), dict) and data["conflicts"].get("mode") in ("ask", "join", "remarkable", "obsidian"):
        values["conflicts"]["mode"] = data["conflicts"]["mode"]
    for group, key in (("notebooks", "writeBack"), ("notebooks", "pageImages"), ("ink", "bringBack")):
        got = data.get(group)
        if isinstance(got, dict) and isinstance(got.get(key), bool):
            values[group][key] = got[key]
    got = data.get("deletions")
    if isinstance(got, dict):
        if got.get("copyDeleted") in ("keep", "restore", "delete"):
            values["deletions"]["copyDeleted"] = got["copyDeleted"]
        if got.get("removal") in ("trash", "permanent"):
            values["deletions"]["removal"] = got["removal"]
        values["deletions"]["agreed"] = got.get("agreed") is True
    if isinstance(data.get("requests"), list):
        values["requests"] = [r for r in data["requests"]
                              if isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("type"), str)][:50]
    before = SETTINGS["values"] if SETTINGS["file"] else None
    if not SETTINGS["file"]:
        log(f"Settings: read from {SETTINGS_FILE} (the plugin)")
    elif before["paused"] != values["paused"]:
        log("Settings: paused" if values["paused"] else "Settings: no longer paused")
    SETTINGS.update(file=True, bad=None, values=values)


def chosen(explicit, paths):
    """The folders that sync: a folder's own choice, else the nearest parent folder's, else
    no. The top level ("") is a choice of its own and no folder's parent."""
    def on(path):
        while True:
            if path in explicit:
                return explicit[path]
            if "/" not in path:
                return False
            path = path.rsplit("/", 1)[0]
    return {p for p in set(paths) | {""} if on(p)}


def ticked_folders(kind, heading, known, paths):
    """The folders to sync for "send" or "import": from the plugin's settings file when
    there is one, else from the settings note. `known` keeps the same record either way,
    which is what the status file hands to a plugin that is starting fresh."""
    if not SETTINGS["file"]:
        return sync_section(heading, known, paths)
    explicit = SETTINGS["values"][kind]
    ticked = chosen(explicit, paths)
    known.clear()
    for p in set(paths) | {""}:
        known[p] = {"checked": p in ticked, "explicit": p in explicit}
    return ticked


def write_status(state, remarkable_folders, ok=True):
    """Tell the plugin how things stand. Written at once when something it shows changes,
    otherwise only as a heartbeat, so the vault is not rewritten on every pass."""
    stable = {
        "version": 1,
        "server": VERSION,
        "ok": ok,
        "paused": SETTINGS["values"]["paused"],
        "settingsFrom": "file" if SETTINGS["file"] else "note",
        "remarkableFolders": sorted(remarkable_folders, key=str.lower),
        "vaultFolders": sorted(vault_folders(), key=str.lower),
        "choices": {kind: {p: v["checked"] for p, v in sorted(state.get(key, {}).items()) if v.get("explicit")}
                    for kind, key in (("send", "send_folders"), ("import", "folders"))},
        "counts": {"notebooks": sum(1 for k in state.get("notebooks", {}).values() if k.get("dir")),
                   "notes": len(state.get("sent", {})),
                   "asNotebook": sum(1 for k in state.get("sent", {}).values() if k.get("mode") == "notebook")},
        "waiting": state.get("waiting"),
        "conflicts": list(state.get("conflicts", []))[-50:],
        "asNotebook": sorted(rel for rel, k in state.get("sent", {}).items() if k.get("mode") == "notebook"),
        "trash": [{k: t.get(k) for k in ("id", "where", "path", "from", "at")} for t in state.get("trash", [])][-100:],
        "notSynced": ([{"kind": "note", "target": rel, "name": rel}
                       for rel, k in sorted(state.get("sent", {}).items()) if k.get("dropped")]
                      + [{"kind": "notebook", "target": nid, "name": k.get("name") or k.get("dir") or nid}
                         for nid, k in sorted(state.get("notebooks", {}).items()) if k.get("dropped")])[:100],
        "done": list(state.get("done", [])),
        "trashDays": TRASH_DAYS,
    }
    now = time.time()
    new_lines = len(RECENT) != STATUS["lines"] or (RECENT and RECENT[-1] != STATUS.get("last"))
    due = (stable != STATUS["stable"] or now - STATUS["written"] >= STATUS_EVERY
           or (new_lines and now - STATUS["written"] >= STATUS_LOG_EVERY))
    if not due:
        return
    body = dict(stable, time=datetime.now().astimezone().isoformat(timespec="seconds"), log=list(RECENT)[-15:])
    write_if_changed(VAULT / STATUS_FILE, json.dumps(body, indent=1, ensure_ascii=False) + "\n")
    STATUS.update(written=now, stable=stable, lines=len(RECENT), last=RECENT[-1] if RECENT else None)


def status_failed():
    """A pass failed before it could report: say so in the status file, keeping what it held."""
    if STATUS["stable"] is None or not STATUS["stable"].get("ok", True):
        return
    stable = dict(STATUS["stable"], ok=False)
    body = dict(stable, time=datetime.now().astimezone().isoformat(timespec="seconds"), log=list(RECENT)[-15:])
    write_if_changed(VAULT / STATUS_FILE, json.dumps(body, indent=1, ensure_ascii=False) + "\n")
    STATUS.update(written=time.time(), stable=stable, lines=len(RECENT), last=RECENT[-1] if RECENT else None)


def retire_settings_note():
    """With the plugin's file in charge, the settings note has no job left."""
    note = VAULT / SETTINGS_NOTE
    if SETTINGS["file"] and note.is_file():
        note.unlink()
        log(f"Removed {SETTINGS_NOTE}: the plugin's settings screen has taken its place")


# ---------- the settings note ----------

def default_settings_note():
    return (
        "# reMarkable sync settings\n\n"
        "Tick a box to choose what syncs. rMObsidian reads this note every few minutes. "
        "New folders appear by themselves, unticked. A subfolder follows its parent until you "
        "tick or untick it yourself.\n\n"
        f"{SEND_HEADING}\n\n"
        f"{BRING_HEADING}\n"
    )


def split_section(text, heading):
    """Return (before, list_lines, after) around the list under `heading` (added at the end
    of the note if it's missing)."""
    lines = text.splitlines()
    try:
        h = next(i for i, l in enumerate(lines) if l.strip() == heading)
    except StopIteration:
        return text.rstrip("\n") + "\n\n" + heading, [], ""
    end = next((i for i in range(h + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[:h + 1]), lines[h + 1:end], "\n".join(lines[end:])


def sync_section(heading, known, paths):
    """Read the ticks under `heading`, apply the follow-the-parent rule, rewrite the list.
    `known` is this list's saved state, `paths` its folders ('' = the top level).
    Return the ticked folders."""
    note = VAULT / SETTINGS_NOTE
    text = note.read_text(encoding="utf-8") if note.exists() else default_settings_note()
    text = text.replace("The notes service reads this note", "rMObsidian reads this note")   # the name before the rename
    before, section, after = split_section(text, heading)

    seen = {}
    for line in section:
        m = CHECK_RE.match(line)
        if m:
            label = m.group(3)
            seen["" if label == TOP_LEVEL else label] = m.group(2).lower() == "x"

    # Parents before children, so a child can follow its parent's final state.
    all_paths = sorted(set(paths) | {""}, key=lambda p: (p.count("/") if p else -1, p.lower()))
    for path in all_paths:
        parent = path.rsplit("/", 1)[0] if "/" in path else None
        parent_checked = known[parent]["checked"] if parent in known else False
        prev = known.get(path)
        if prev and path in seen and seen[path] != prev["checked"]:
            # The box differs from what the server last wrote: the user's own choice.
            known[path] = {"checked": seen[path], "explicit": True}
        elif prev and prev["explicit"]:
            continue
        elif prev is None and path in seen:
            # Listed in the note but unknown to the state (for example, state was reset).
            explicit = parent is None or seen[path] != parent_checked
            known[path] = {"checked": seen[path], "explicit": explicit}
        elif parent is not None:
            known[path] = {"checked": parent_checked, "explicit": False}
        else:
            known[path] = {"checked": prev["checked"] if prev else False, "explicit": False}
    for gone in set(known) - set(all_paths):
        del known[gone]

    items = []
    for path in sorted(all_paths, key=lambda p: (p == "", p.lower())):
        depth = path.count("/") if path else 0
        box = "x" if known[path]["checked"] else " "
        items.append(f"{'    ' * depth}- [{box}] {path or TOP_LEVEL}")
    new_text = before + "\n" + "\n".join(items) + "\n" + (("\n" + after.strip("\n") + "\n") if after.strip() else "")
    if write_if_changed(note, new_text):
        log(f"Updated {SETTINGS_NOTE}")
    return {p for p, v in known.items() if v["checked"]}


def sync_settings(state, folders):
    """The 'Bring into Obsidian' list: reMarkable folders. Return the ticked ones."""
    return ticked_folders("import", BRING_HEADING, state["folders"], folders)


def is_note_folder(p: Path):
    """A folder made for one note and its ink: "Trip/" holding "Trip.md"."""
    return p.is_dir() and (p / f"{p.name}.md").is_file()


def vault_folders():
    """Vault folders that can be sent: all but hidden ones, the reMarkable import, and
    note folders (those count as the note itself, so they are not listed). Only folders
    with a file somewhere inside count: when a folder is deleted in Obsidian, its files go
    but the empty folder stays behind in this copy of the vault, and must not be offered."""
    holding = set()
    for p in VAULT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(VAULT)
        if any(part.startswith(".") for part in rel.parts) or rel.parts[0] == IMPORT_DIR:
            continue
        for k in range(1, len(rel.parts)):
            holding.add(rel.parts[:k])
    out = set()
    for parts in holding:
        if any(is_note_folder(VAULT.joinpath(*parts[:k])) for k in range(1, len(parts) + 1)):
            continue
        out.add("/".join(parts))
    return out


# ---------- one notebook ----------

def page_order(content):
    """Page ids in order, plus each page's template name."""
    if content.get("pages"):
        names = content.get("pageTemplates") or []
        return [(pid, names[i] if i < len(names) else "") for i, pid in enumerate(content["pages"])]
    cpages = (content.get("cPages") or {}).get("pages") or []
    cpages = sorted(cpages, key=lambda p: (p.get("idx") or {}).get("value", ""))
    return [(p["id"], (p.get("template") or {}).get("value", "")) for p in cpages if not p.get("deleted")]


# ---------- rmscene / rmc setup ----------

# Paragraph styles stored by the reMarkable (codes measured on firmware 3.29). rmscene 0.8
# only knows 0-7, so 8-11 are added before anything is read. 8 and 9 are an unticked and
# a ticked checkbox below the first level (9 inferred from 6/7/8; the log names any
# code that isn't in this table).
STYLE_PREFIX = {0: "", 1: "", 2: "# ", 3: "## ", 4: "- ", 5: "- ", 6: "- [ ] ", 7: "- [x] ",
                8: "- [ ] ", 9: "- [x] ", 10: "1. ", 11: "1. "}
# Firmware 3.29 stores extra details next to some styles, which rmscene skips. Measured:
#   lists: field 2 = 3, field 3 = kind * 16 + indent (kind 0 bullet, 1 check, 2 number;
#          indent 1 = second level, 2 = third level)
#   Subheading 1: style 3 with field 2 = 2, field 3 = 3; Subheading 2: style 3 with nothing
STYLE_EXTRA = {}  # paragraph start id -> {field: value}
STYLE_RAW = {}    # paragraph start id -> the same details as raw bytes, written back unchanged
RM = None  # rmscene / rmc modules, loaded once in setup()


def parse_fields(raw):
    """Decode a few tagged values (tag byte: field << 4 | type; type 1 = 1 byte, 4 = 4 bytes)."""
    fields, i = {}, 0
    while i < len(raw):
        field, kind = raw[i] >> 4, raw[i] & 0x0F
        size = {1: 1, 4: 4, 8: 8}.get(kind)
        if size is None or i + 1 + size > len(raw):
            break
        fields[field] = int.from_bytes(raw[i + 1:i + 1 + size], "little")
        i += 1 + size
    return fields


def setup():
    """Load rmscene and rmc, teach rmscene the newer style codes, and set the page size."""
    global RM
    import enum
    import logging
    # rmscene warns about parts of 3.29 files it skips (handled above or not needed here).
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    from rmscene import scene_items as si
    codes = {m.name: m.value for m in si.ParagraphStyle}
    codes.update({f"CODE_{i}": i for i in range(8, 32) if i not in codes.values()})
    si.ParagraphStyle = enum.IntEnum("ParagraphStyle", codes)
    from rmscene import scene_stream
    from rmscene.tagged_block_common import LwwValue

    def text_format_from_stream(stream):
        # Same as rmscene's reader, but keeps the extra details (list levels, subheading 1).
        char_id = stream.data.read_crdt_id()
        timestamp = stream.read_id(1)
        with stream.read_subblock(2) as block:
            stream.data.read_uint8()
            code = stream.data.read_uint8()
            extra = stream.data.read_bytes(block.size - 2) if block.size > 2 else b""
        if extra:
            STYLE_EXTRA[(char_id.part1, char_id.part2)] = parse_fields(extra)
            STYLE_RAW[(char_id.part1, char_id.part2)] = extra
        try:
            style = si.ParagraphStyle(code)
        except ValueError:
            style = si.ParagraphStyle.PLAIN
        return char_id, LwwValue(timestamp, style)

    def text_format_to_stream(char_id, value, writer):
        # Same as rmscene's writer, plus the extra details read above (or set by write-back).
        writer.data.write_crdt_id(char_id)
        writer.write_id(1, value.timestamp)
        with writer.write_subblock(2):
            writer.data.write_uint8(17)
            writer.data.write_uint8(int(value.value))
            writer.data.write_bytes(STYLE_RAW.get((char_id.part1, char_id.part2), b""))

    scene_stream.text_format_from_stream = text_format_from_stream
    scene_stream.text_format_to_stream = text_format_to_stream
    from rmscene import read_tree
    from rmscene.text import TextDocument
    from rmc.exporters import svg as rmsvg
    from rmc.exporters import writing_tools as pens

    # rmc draws the brush in inverted colours and the ballpoint always grey; blend the
    # pen's own colour with the paper by pressure instead (black ink comes out the same).
    def brush_color(self, speed, direction, width, pressure, last_width):
        intensity = pens.clamp(((pressure / 255) ** 1.5 - 0.2 * ((speed / 4) / 50)) * 1.5)
        r, g, b, a = self.base_color
        return "rgba" + str((int(255 - intensity * (255 - r)), int(255 - intensity * (255 - g)),
                             int(255 - intensity * (255 - b)), a))

    def ballpoint_color(self, speed, direction, width, pressure, last_width):
        intensity = pens.clamp((0.1 * -((speed / 4) / 35)) + (1.2 * pressure / 255) + 0.5)
        shade = min(abs(intensity - 1), 60 / 255)
        r, g, b, _ = self.base_color
        return "rgb" + str((int(r + shade * (255 - r)), int(g + shade * (255 - g)), int(b + shade * (255 - b))))

    pens.Brush.get_segment_color = brush_color
    pens.Ballpoint.get_segment_color = ballpoint_color
    # Strokes: our own drawing, measured against the reMarkable (see rm_ink.py).
    rmsvg.draw_stroke = lambda item, output: rm_ink.draw_stroke(item, output, rmsvg.scale, rmsvg.xx, rmsvg.yy)
    # rmc never draws a page smaller than a reMarkable 2 screen (1404 x 1872), which pads
    # smaller reMarkables with wide margins. Use this reMarkable's page instead.
    rmsvg.SCREEN_WIDTH, rmsvg.SCREEN_HEIGHT = PAGE_WIDTH, PAGE_HEIGHT
    rmsvg.get_bounding_box.__defaults__ = ((-(PAGE_WIDTH // 2), PAGE_WIDTH // 2, 0, PAGE_HEIGHT),)
    # Typed text: drawn with our own layout (styles, list markers, wrapping), and the ink
    # anchored to it placed on the same lines (rmc's own version ignores both).
    from rmscene.tagged_block_common import CrdtId as _CrdtId
    from rmscene.text import TextDocument as _TextDocument
    text_bottom = {"y": 0}

    def build_anchor_pos(text):
        if text is None:
            text_bottom["y"] = 0
            return {_CrdtId(0, 281474976710654): 0, _CrdtId(0, 281474976710655): PAGE_HEIGHT}
        _, anchors, bottom = rm_text.layout(text, _TextDocument, STYLE_EXTRA, _CrdtId)
        text_bottom["y"] = bottom
        return anchors

    def draw_text(text, output):
        drawn, _, _ = rm_text.layout(text, _TextDocument, STYLE_EXTRA, _CrdtId)
        output.write(f'<g transform="scale({rmsvg.SCALE})">' + rm_text.draw(drawn) + "</g>\n")

    if all((rm_text.FONTS_DIR / f).exists() for f in (rm_text.SANS, rm_text.SERIF)):
        rmsvg.build_anchor_pos, rmsvg.draw_text = build_anchor_pos, draw_text
    else:
        log(f"Fonts missing in {rm_text.FONTS_DIR}: page images are drawn without typed text")
        rmsvg.draw_text = lambda *args, **kwargs: None
    # Layers hidden on the reMarkable are not drawn, and don't make the page bigger.
    draw_group, bounding_box = rmsvg.draw_group, rmsvg.get_bounding_box

    def visible_draw_group(item, output, anchor_pos):
        """rmc's draw_group, plus highlights the reMarkable snapped to a PDF's text (stored as
        rectangles, not strokes, so rmc skips them)."""
        if not is_visible(item):
            return
        ax, ay = rmsvg.get_anchor(item, anchor_pos)
        output.write(f'<g transform="translate({rmsvg.xx(ax)}, {rmsvg.yy(ay)})">\n')
        for child in item.children.values():
            if isinstance(child, RM["si"].Group):
                visible_draw_group(child, output, anchor_pos)
            elif isinstance(child, RM["si"].Line):
                rmsvg.draw_stroke(child, output)
            elif isinstance(child, RM["si"].GlyphRange):
                rm_ink.draw_glyph_range(child, output, rmsvg.scale)
        output.write("</g>\n")

    page_box = bounding_box.__defaults__[0]

    def visible_bounding_box(item, anchor_pos, default=page_box):
        if not is_visible(item):
            box = default
        else:
            box = bounding_box(item, anchor_pos, default)
        if default is page_box:  # the whole page
            # Make room for long text. And start at the page's top edge, as the reMarkable does
            # (a page only grows downwards); anything above it is left out of the image.
            if box[2] < 0:
                log(f"Page content above the top edge (y = {box[2]:.0f}) left out of the image")
            box = (box[0], box[1], 0, max(box[3], text_bottom["y"] + 40))
        return box

    rmsvg.draw_group, rmsvg.get_bounding_box = visible_draw_group, visible_bounding_box
    from rmscene.tagged_block_common import CrdtId
    from rmscene.crdt_sequence import CrdtSequence, CrdtSequenceItem
    from rmscene.text import expand_text_items
    RM = {"si": si, "read_tree": read_tree, "TextDocument": TextDocument, "svg": rmsvg,
          "ss": scene_stream, "CrdtId": CrdtId, "LwwValue": LwwValue, "CrdtSequence": CrdtSequence,
          "CrdtSequenceItem": CrdtSequenceItem, "expand_text_items": expand_text_items}
    log(f"Page size {PAGE_WIDTH} x {PAGE_HEIGHT} units; templates from {TEMPLATES}")


# ---------- page conversion ----------

def span_md(span):
    text = span.s
    core = text.strip()
    if not core:
        return text
    lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    bold = span.properties.get("font-weight") == "bold"
    italic = span.properties.get("font-style") == "italic"
    mark = "***" if bold and italic else "**" if bold else "*" if italic else ""
    return f"{lead}{mark}{core}{mark}{trail}"


def text_to_markdown(root_text):
    lines = []
    counters = {}                                  # numbered lists: level -> the last number given
    for para in RM["TextDocument"].from_scene_item(root_text).contents:
        code = int(para.style.value)
        body = "".join(span_md(s) for s in para.contents)
        if code not in STYLE_PREFIX:
            log(f"Unknown paragraph style {code}, kept as body text")
        prefix = STYLE_PREFIX.get(code, "")
        extra = STYLE_EXTRA.get((para.start_id.part1, para.start_id.part2), {})
        indent = 0
        if extra.get(2) == 3:                      # a list item with a level
            indent = extra.get(3, 0) & 0x0F
        elif code in (5, 8, 9, 11):                # older files: second level only
            indent = 1
        if code == 3 and not (extra.get(2) == 2 and extra.get(3) == 3):
            prefix = "### "                        # Subheading 2
        if code in (6, 8) and extra.get(2) == 3 and (extra.get(3, 0) >> 8) & 1:
            prefix = "- [x] "                      # shown ticked on the reMarkable through its list
        # The reMarkable stores "a numbered item", not its number: count them here, the way it
        # shows them. A deeper item leaves the outer count alone; anything else at the same
        # level or above, or an empty line, ends that list.
        if not body.strip():
            counters.clear()
        elif code in (10, 11):
            counters[indent] = counters.get(indent, 0) + 1
            for deeper in [k for k in counters if k > indent]:
                del counters[deeper]
            prefix = f"{counters[indent]}. "
        else:
            for same in [k for k in counters if k >= indent]:
                del counters[same]
        lines.append(("\t" * indent + prefix + body) if body.strip() else "")
    return "\n".join(lines).strip("\n")


def is_visible(item):
    visible = getattr(item, "visible", None)
    return visible is None or bool(getattr(visible, "value", True))


def has_ink(group):
    """True if any visible layer of the page has a stroke."""
    if not is_visible(group):
        return False
    for child in group.children.values():
        if isinstance(child, (RM["si"].Line, RM["si"].GlyphRange)):
            return True
        if isinstance(child, RM["si"].Group) and has_ink(child):
            return True
    return False


def template_layer(name, bbox):
    """SVG elements for a page's template, in page units (x = 0 at the page middle)."""
    if not name or name.lower() == "blank":
        return []
    half = TEMPLATE_W / 2
    view = (bbox[0] + half, bbox[1] + half, bbox[2], bbox[3])
    if name in HEXAGONS:
        side, cx, cy = HEXAGONS[name]
        return [f'<g transform="translate({-half} 0)">'] + rm_templates.hexagon_grid(side, cx + half, cy, view) + ["</g>"]
    path = TEMPLATES / f"{name}.template"
    if not path.exists():
        log(f"Template '{name}' not found, page drawn without it")
        return []
    try:
        items, landscape = rm_templates.render_template(path, TEMPLATE_W, TEMPLATE_H, view)
    except Exception as e:
        log(f"Template '{name}' could not be drawn: {e}")
        return []
    if landscape:
        return []  # landscape pages are not handled yet
    return [f'<g transform="translate({-half} 0)">'] + items + ["</g>"]


def page_svg(tree, template_name):
    """The page's ink on white paper, with its template underneath."""
    rmsvg = RM["svg"]
    buf = io.StringIO()
    rmsvg.tree_to_svg(tree, buf)
    svg = buf.getvalue()
    m = re.search(r'(<svg [^>]*viewBox="([^ ]+) ([^ ]+) ([^ ]+) ([^"]+)">)', svg)
    vx, vy, vw, vh = (float(v) for v in m.groups()[1:])
    s = rmsvg.SCALE
    bbox = (vx / s, (vx + vw) / s, vy / s, (vy + vh) / s)
    # The template is the page's background layer; it can be hidden on the reMarkable too.
    info = getattr(tree, "scene_info", None)
    shown = getattr(getattr(info, "background_visible", None), "value", True)
    layer = template_layer(template_name, bbox) if shown is not False else []
    paper = (f'<defs>{rm_ink.defs((vx, vy, vw, vh))}</defs>'
             f'<rect x="{vx}" y="{vy}" width="{vw}" height="{vh}" fill="white"/>')
    tmpl = (f'<g transform="scale({s})" opacity="{TEMPLATE_OPACITY}">' + "".join(layer) + "</g>") if layer else ""
    return svg[:m.end()] + paper + tmpl + svg[m.end():]


# ---------- notebook layout ----------
#
#   reMarkable/<reMarkable folders>/<Notebook>/<Notebook>.md                 the notebook note
#   reMarkable/<reMarkable folders>/<Notebook>/<Notebook> Pages/Page 01.md   one note per page
#   reMarkable/<reMarkable folders>/<Notebook>/<Notebook> Pages/Page 01-<hash>.svg   its ink

LAYOUT = 4
# How page notes look inside the notebook note. 2: the notebook note shows only each page's
# image (an embedded block, ^page), and the text is edited in the page note itself.
VIEW = 4  # 3: images in "<Notebook> Images", numbered page headings; 4: new ink drawing (redraws all once)
PAGE_BLOCK = "page"


def notebook_dir_for(nb, state, folders):
    """The notebook's own folder. Avoids clashing with a reMarkable folder of the same name."""
    base = VAULT / IMPORT_DIR / Path(*[safe_name(p) for p in nb["folder"].split("/") if p])
    remarkable_folders = {str(VAULT / IMPORT_DIR / Path(*[safe_name(p) for p in f.split("/")])) for f in folders}
    taken = {v.get("dir") for k, v in state["notebooks"].items() if k != nb["id"]}
    name, i = safe_name(nb["name"]), 2
    path = base / name
    while str(path.relative_to(VAULT)) in taken or str(path) in remarkable_folders:
        path = base / f"{name} ({i})"
        i += 1
    return path


def cover_name(nb_dir):
    return nb_dir / f"{nb_dir.name}.md"


def pages_dir(nb_dir):
    return nb_dir / f"{nb_dir.name} Pages"


def images_dir(nb_dir):
    """The page images, beside the Pages folder, so that folder shows only page notes."""
    return nb_dir / f"{nb_dir.name} Images"


def remove_service_pages(folder):
    """Delete page notes and page images the server made in an earlier layout."""
    for pattern in ("Page *.md", "Page *.svg"):
        for f in folder.glob(pattern):
            f.unlink()
    ink = folder / "_ink"
    if ink.exists():
        for f in ink.iterdir():
            f.unlink()
        ink.rmdir()


def resolve_notebook_dir(nb, state, folders):
    """Where the notebook lives now. Moves it if it was renamed or moved on the reMarkable, and
    moves notebooks from earlier layouts (their pages are rebuilt, your notes are kept)."""
    new = notebook_dir_for(nb, state, folders)
    known = state["notebooks"].get(nb["id"], {})
    old_rel = known.get("dir")
    if old_rel:
        old = VAULT / old_rel
        if known.get("layout") != LAYOUT and old.exists():
            beside = old.parent / f"{old.name}.md"      # layout 3: note next to the folder
            if beside.exists() and not cover_name(old).exists():
                beside.rename(cover_name(old))
            remove_service_pages(old)                   # layouts 2 and 3: pages in the folder
            log(f"Moved {old_rel} to the notebook-folder layout")
        if old_rel != str(new.relative_to(VAULT)) and old.exists() and not new.exists():
            ensure_dir(new.parent)
            old.rename(new)
            if (new / f"{old.name}.md").exists() and not cover_name(new).exists():
                (new / f"{old.name}.md").rename(cover_name(new))
            if (new / f"{old.name} Pages").exists() and not pages_dir(new).exists():
                (new / f"{old.name} Pages").rename(pages_dir(new))
            if (new / f"{old.name} Images").exists() and not images_dir(new).exists():
                (new / f"{old.name} Images").rename(images_dir(new))
            log(f"Moved {old_rel} -> {new.relative_to(VAULT)} (renamed or moved on the reMarkable)")
    elif known.get("note"):
        migrate_v1(nb, known, new)
    return new


def migrate_v1(nb, known, new_dir):
    """Move a notebook note from the first layout (one note with %% markers) into the new one."""
    old = VAULT / known["note"]
    if old.exists() and not cover_name(new_dir).exists():
        text = old.read_text(encoding="utf-8")
        text = re.sub(r"^---\nremarkable_id: [^\n]*\n---\n*", "", text)
        if START in text and END in text:
            text = text[:text.index(START)] + text[text.index(END) + len(END):]
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        old.unlink()
        write_if_changed(cover_name(new_dir), text + ("\n\n" if text else ""))
        log(f"Moved {known['note']} to {cover_name(new_dir).relative_to(VAULT)} (new layout)")
    old_pages = VAULT / IMPORT_DIR / "_pages" / nb["id"]
    if old_pages.exists():
        for f in old_pages.iterdir():
            f.unlink()
        old_pages.rmdir()


def cover_status(cover):
    if not cover.exists():
        return "ok"
    fm = re.match(r"^---\n(.*?)\n---", cover.read_text(encoding="utf-8"), re.S)
    if fm and re.search(r"^remarkable:\s*frozen\s*$", fm.group(1), re.M):
        return "frozen"
    return "ok"


def write_cover(cover, pdir, page_names, whole=False):
    """Your own notes stay above the '## Pages' heading; the list below it is the server's."""
    nb_rel = str(pdir.relative_to(VAULT))
    # A numbered heading per page (a link: tap it to open the page and edit its text),
    # then the page's image.
    # Normally the page's image alone (the block ^page). With page images switched off a
    # typed page has no image, so the whole page note is shown.
    part = "" if whole else f"#^{PAGE_BLOCK}"
    pages = "\n\n".join(f"### [[{nb_rel}/{p}|Page {int(p.split()[-1])}]]\n![[{nb_rel}/{p}{part}]]"
                         for p in page_names)
    block = f"{PAGES_HEADING}\n\n{pages}\n"
    if cover.exists():
        text = cover.read_text(encoding="utf-8")
        idx = text.rfind(PAGES_HEADING)
        head = text[:idx] if idx >= 0 else text.rstrip("\n") + "\n\n"
        new = head + block
    else:
        new = block
    return write_if_changed(cover, new)


def import_notebook(nb, state, folders):
    nb_dir = resolve_notebook_dir(nb, state, folders)
    cover = cover_name(nb_dir)
    pdir = pages_dir(nb_dir)
    rel = str(pdir.relative_to(VAULT))
    idir = images_dir(nb_dir)
    irel = str(idir.relative_to(VAULT))
    record = {"stamp": nb["stamp"], "dir": str(nb_dir.relative_to(VAULT)), "layout": LAYOUT,
              "images": SETTINGS["values"]["notebooks"]["pageImages"],
              "view": VIEW, "folder": nb["folder"]}
    if cover_status(cover) == "frozen":
        state["notebooks"][nb["id"]] = dict(state["notebooks"].get(nb["id"], {}), **record)
        return "skipped (frozen)"

    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "--id", nb["id"]], cwd=tmp)
        archives = list(Path(tmp).glob("*.rmdoc"))
        if not archives:
            raise RuntimeError("download produced no .rmdoc file")
        with zipfile.ZipFile(archives[0]) as z:
            z.extractall(tmp)
        content_file = next(Path(tmp).glob("*.content"), None)
        content = json.loads(content_file.read_text()) if content_file else {}
        if content.get("fileType") not in (None, "", "notebook"):
            # PDFs and ebooks belong to Flow 2; remember the version so we don't download again.
            state["notebooks"][nb["id"]] = {"stamp": nb["stamp"], "kind": "other"}
            return "skipped (not a notebook)"

        doc_dir = Path(tmp) / nb["id"]
        pages, new_images = [], 0
        raws, heads = {}, {}
        for n, (page_id, template) in enumerate(page_order(content), start=1):
            rm = doc_dir / f"{page_id}.rm"
            text, image, svg_name = "", "", None
            tree = None
            if rm.exists():
                STYLE_EXTRA.clear()  # extra style details belong to one page
                STYLE_RAW.clear()
                try:
                    with open(rm, "rb") as fh:
                        tree = RM["read_tree"](fh)
                    if tree.root_text is not None:
                        text = text_to_markdown(tree.root_text)
                except Exception as e:  # one unreadable page must not stop the notebook
                    log(f"{nb['name']} page {n}: could not be read ({e}); kept as it was")
                    pages.append((f"Page {n:02d}", None, None, page_id, None))
                    continue
            if tree is not None:
                # With page images switched off, only pages with handwriting get one: their
                # image is all there is to show. Typed pages are their text.
                if has_ink(tree.root) or (text.strip() and SETTINGS["values"]["notebooks"]["pageImages"]):
                    svg = page_svg(tree, template)
                    # A new name whenever the drawing changes, so Obsidian can't show a cached old image.
                    digest = hashlib.sha1(svg.encode("utf-8")).hexdigest()[:8]
                    svg_name = f"Page {n:02d}-{digest}.svg"
                    if write_if_changed(idir / svg_name, svg):
                        new_images += 1
                    image = f"![[{irel}/{svg_name}]] ^{PAGE_BLOCK}"
                raws[page_id], heads[page_id] = rm.read_bytes(), image
            # The image first and the text below it. The image line carries the block id the
            # notebook note embeds, so the notebook shows the image only; a page with nothing
            # on it shows the blank marker instead.
            blank = "" if text.strip() else f"*(blank page)* ^{PAGE_BLOCK}"
            body = "\n\n".join(x for x in (image or blank, text) if x)
            pages.append((f"Page {n:02d}", body, svg_name, page_id, text))

    # New images go out first. The page notes that point to them are written a little later,
    # so a phone receives each image before the note that shows it (otherwise the page shows
    # "could not be found" for a moment and the notebook jumps).
    if new_images:
        time.sleep(IMAGE_LEAD)
    changed = 0
    previous_pages = state["notebooks"].get(nb["id"], {}).get("pages") or {}
    kept = {}
    for page_name, body, _svg, page_id, text in pages:
        if body is None:
            # Unreadable this time: keep the existing page note, or leave a placeholder so
            # the notebook note doesn't show a missing page.
            if not (pdir / f"{page_name}.md").exists():
                write_if_changed(pdir / f"{page_name}.md", f"*(this page could not be read; see the rmobsidian log)* ^{PAGE_BLOCK}\n")
            continue
        path = pdir / f"{page_name}.md"
        data = (body + "\n").encode("utf-8")
        old = previous_pages.get(page_id, {})
        if old.get("hold") and (VAULT / old["hold"]).is_file() and path.exists():
            kept[page_id] = old           # a conflict on this page waits for a choice
            continue
        mine = path.exists() and old.get("written") and hashlib.sha1(path.read_bytes()).hexdigest() != old["written"]
        clocked = old.get("clock_from") is not None and old.get("clock_to") is not None and old.get("before") is not None
        if (clocked and not mine and path.exists() and page_id in raws and not same_words(text, old.get("text") or "")
                and SETTINGS["values"]["conflicts"]["mode"] == "ask"):
            # The reMarkable merges by itself: when it comes back with edits of its own and
            # finds Obsidian's in the cloud, it combines the two and uploads one page.
            # Text it wrote without having seen ours carries id counters no higher than
            # ours. With "always ask", the two sides are taken apart again and shown.
            author = state["notebooks"].get(nb["id"], {}).get("author") or ""
            newer = apart_ids(raws[page_id], author, old["clock_from"], None)
            made = [c for c in newer if c <= old["clock_to"]]
            log(f"{page_name}: the reMarkable's page after Obsidian's edits: its new text has counters "
                f"{(str(newer[0]) + ' to ' + str(newer[-1])) if newer else 'none'}; the page stood at {old['clock_from']} "
                f"before Obsidian's edits and at {old['clock_to']} after; {len(made)} of {len(newer)} written apart")
            remarkable_only = None
            if made:
                try:
                    remarkable_only = remarkable_side(raws[page_id], author, old["clock_from"], old["before"])
                except Exception as e:
                    log(f"{page_name}: the reMarkable's own side could not be read out of the merged page ({e})")
            if remarkable_only is not None and not same_words(remarkable_only, text):
                copy = save_obsidian_copy(path)       # the Obsidian side, as the note has it
                own = page_note_body(heads.get(page_id, ""), remarkable_only).encode("utf-8")
                write_if_changed(path, own)
                changed += 1
                kept[page_id] = {"name": page_name, "text": text, "written": hashlib.sha1(own).hexdigest(),
                                 "hold": copy.relative_to(VAULT).as_posix()}
                log(f"{page_name}: edited on the reMarkable and in Obsidian while the two were apart; the reMarkable's own "
                    f"edits are in the note, your Obsidian version is saved as {copy.name}")
                continue
        if path.exists() and old.get("written") and hashlib.sha1(path.read_bytes()).hexdigest() != old["written"]:
            # You edited this note since the server last wrote it. Keep your text; the
            # write-back sends it, and the reMarkable's copy is updated after that.
            log(f"{page_name}: kept your edit (it will be sent to the reMarkable)")
            kept[page_id] = old
            continue
        if write_if_changed(path, data):
            changed += 1
        kept[page_id] = {"name": page_name, "text": text, "written": hashlib.sha1(data).hexdigest()}
        if "format_after" in old:
            kept[page_id]["format_after"] = old["format_after"]
        if clocked and same_words(text, old.get("text") or ""):
            # The reMarkable has not answered what the server wrote yet: still to be judged.
            kept[page_id].update(before=old["before"], clock_from=old["clock_from"], clock_to=old["clock_to"])

    # Remove only what the server made and no longer needs. Old images are kept for a few
    # minutes, so a phone that still shows the previous version never loses its image.
    page_names = [p[0] for p in pages]
    current = {p[2] for p in pages if p[2]}
    keep = {idir / n for n in current}
    for name, body, *_ in pages:
        if body is None:  # keep the last good image of a page that couldn't be read
            keep |= set(idir.glob(f"{name}-*.svg")) | set(pdir.glob(f"{name}-*.svg"))
            current |= {f.name for f in idir.glob(f"{name}-*.svg")}
    # Images in the Pages folder were put there by the previous version: all old now.
    for f in [*idir.glob("Page *.svg"), *pdir.glob("Page *.svg")]:
        if f not in keep and time.time() - f.stat().st_mtime > OLD_IMAGE_GRACE:
            f.unlink()
    for f in pdir.glob("Page *.md"):
        # Only the server's own page notes ("Page 07"), never "Page 07 (Obsidian copy)".
        if re.fullmatch(r"Page \d+", f.stem) and f.stem not in page_names:
            f.unlink()

    cover_changed = write_cover(cover, pdir, page_names, whole=not SETTINGS["values"]["notebooks"]["pageImages"])
    files = [f"{rel}/{p}.md" for p in page_names] + [f"{irel}/{c}" for c in current if (idir / c).exists()]
    files.append(str(cover.relative_to(VAULT)))
    previous = state["notebooks"].get(nb["id"], {})
    state["notebooks"][nb["id"]] = dict(
        record, files=files, author=previous.get("author"), count=len(pages),
        # What each page note's text was when written, to recognise your edits later.
        pages={pid: info for pid, info in kept.items() if info.get("text") is not None})
    return f"{'cover updated' if cover_changed else 'cover unchanged'}, {changed} page(s) changed"


# ---------- write-back (Obsidian -> reMarkable) ----------

IMAGE_LINE = re.compile(r"^!\[\[.*/Page \d+-[0-9a-f]{8}\.svg\]\](\s*\^\w+)?\s*$")
BLANK_LINE = re.compile(r"^\*\(blank page\)\*(\s*\^\w+)?\s*$")


def writeback_on(nb):
    if not SETTINGS["values"]["notebooks"]["writeBack"]:
        return False
    if "*" in WRITEBACK_FOLDERS:
        return True  # notebooks list already leaves out EXCLUDED_TOP
    return any(nb["folder"] == f or nb["folder"].startswith(f + "/") for f in WRITEBACK_FOLDERS)


def note_text(path):
    """The text part of a page note: without the page image and the blank-page marker."""
    lines = [l for l in path.read_text(encoding="utf-8").split("\n")
             if not IMAGE_LINE.match(l) and not BLANK_LINE.match(l.strip())]
    return "\n".join(lines).strip("\n")


def page_note_body(head, text):
    """A page note's content: its image line (or the blank-page marker) and its text."""
    blank = "" if text.strip() else f"*(blank page)* ^{PAGE_BLOCK}"
    return "\n\n".join(x for x in (head or blank, text) if x) + "\n"


def set_note_text(path, text):
    """Put other text into a page note; its image line stays. Returns the bytes written."""
    head = next((l for l in path.read_text(encoding="utf-8").split("\n") if IMAGE_LINE.match(l)), "")
    data = page_note_body(head, text).encode("utf-8")
    path.write_bytes(data)
    return data


class PageChanged(LookupError):
    """The reMarkable's page no longer reads the way the server last saw it."""
    def __init__(self, message, current=None):
        super().__init__(message)
        self.current = current      # the page's text now; None when the page is gone


CONFLICTS = []          # found in this pass: (note path, copy path); see settle_conflicts()


def save_obsidian_copy(path):
    """The same text was changed on the reMarkable and in Obsidian. The reMarkable's version goes
    into the note; the Obsidian version is kept beside it, and settle_conflicts() decides
    what becomes of the two."""
    copy = path.with_name(f"{path.stem} (copy).md")
    if copy.exists():
        copy = path.with_name(f"{path.stem} (copy {datetime.now():%Y-%m-%d %H%M}).md")
    copy.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    CONFLICTS.append((path, copy))
    return copy


def settle_conflicts(state):
    """At the end of a pass, when the note holds the reMarkable's version: list each new
    conflict for the plugin, or let one side win, as the setting says. Conflicts whose copy
    is gone were settled in the plugin and are forgotten."""
    listed = [c for c in state.get("conflicts", []) if (VAULT / c["copy"]).is_file() and (VAULT / c["note"]).is_file()]
    found = list(CONFLICTS)
    CONFLICTS.clear()
    mode = SETTINGS["values"]["conflicts"]["mode"]
    for note, copy in found:
        if not (note.is_file() and copy.is_file()):
            continue
        rel, crel = note.relative_to(VAULT).as_posix(), copy.relative_to(VAULT).as_posix()
        try:
            if mode == "remarkable":
                log(f"Conflict: {rel}: the reMarkable's version is kept; yours: {remove_vault_path(state, crel)}")
            elif mode == "obsidian":
                # Your version goes back into the note; the next pass sends it to the reMarkable
                # like any edit made in Obsidian. The reMarkable's version is set aside.
                aside = note.with_name(f"{note.stem} (reMarkable version).md")
                aside.write_text(note.read_text(encoding="utf-8"), encoding="utf-8")
                note.write_text(copy.read_text(encoding="utf-8"), encoding="utf-8")
                copy.unlink()
                where = remove_vault_path(state, aside.relative_to(VAULT).as_posix())
                log(f"Conflict: {rel}: your Obsidian version is kept and goes to the reMarkable; the reMarkable's version: {where}")
            else:
                listed.append({"id": uuid.uuid4().hex[:10], "note": rel, "copy": crel, "at": int(time.time())})
                log(f"Conflict: {rel}: both versions are kept; choose in the plugin")
        except Exception as e:
            log(f"Conflict: {rel}: ERROR {e}")
    state["conflicts"] = listed


def page_clock(blocks):
    """The highest id counter in use on a page. Every new piece of text gets the next one,
    whoever writes it, so a counter says what its writer had seen at that moment."""
    top = rm_writeback.max_clock(blocks, RM)
    for b in blocks:
        if isinstance(b, RM["ss"].RootTextBlock):
            for item in b.value.items.sequence_items():
                n = len(item.value) if isinstance(item.value, str) else 1
                if item.item_id.part2 < 0xFFFFFFFF0000:
                    top = max(top, item.item_id.part2 + max(n, 1) - 1)
    return top


def apart_ids(raw, author_uuid, low, high):
    """Text on a page that someone other than this server wrote with a counter above `low`
    and not above `high`. With `low` the page's clock before the server wrote, and `high`
    its clock after, that is text written without having seen what the server wrote: on a
    reMarkable that was offline, or had the notebook open, and merged the two afterwards."""
    blocks = list(RM["ss"].read_blocks(io.BytesIO(raw)))
    authors = next((b for b in blocks if isinstance(b, RM["ss"].AuthorIdsBlock)), None)
    me = next((n for n, u in authors.author_uuids.items() if str(u) == author_uuid), None) if authors else None
    found = []
    for b in blocks:
        if isinstance(b, RM["ss"].RootTextBlock):
            for item in b.value.items.sequence_items():
                c = item.item_id.part2
                if (isinstance(item.value, str) and item.value and not item.deleted_length
                        and item.item_id.part1 != me and low < c and (high is None or c <= high)):
                    found.append(c)
    return sorted(found)


def without_ours(raw, author_uuid, low, everyone=False):
    """A page's text as it would read without what this server wrote after the page's
    clock stood at `low`. With `everyone`, also without what anybody else wrote since:
    what is left of the page as it was then. (Text removed in that time stays removed: a
    page does not record who removed what. remarkable_side() makes up for that.)"""
    blocks = list(RM["ss"].read_blocks(io.BytesIO(raw)))
    authors = next((b for b in blocks if isinstance(b, RM["ss"].AuthorIdsBlock)), None)
    me = next((n for n, u in authors.author_uuids.items() if str(u) == author_uuid), None) if authors else None
    Item = RM["CrdtSequenceItem"]
    for b in blocks:
        if isinstance(b, RM["ss"].RootTextBlock):
            kept = []
            for item in b.value.items.sequence_items():
                ours = (everyone or item.item_id.part1 == me) and low < item.item_id.part2 < 0xFFFFFFFF0000
                if ours and not item.deleted_length:
                    n = len(item.value) if isinstance(item.value, str) else 1
                    item = Item(item.item_id, item.left_id, item.right_id, max(n, 1), "")
                kept.append(item)
            b.value.items = RM["CrdtSequence"](kept)
    out = io.BytesIO()
    RM["ss"].write_blocks(out, blocks)
    return page_text(out.getvalue())[0]


def remarkable_side(raw, author_uuid, low, before):
    """The reMarkable's own version of a page it merged with ours by itself: the page as the
    reMarkable last had it (`before`) plus what the reMarkable typed since. Read from the merged
    page: what the reMarkable typed is what remains when our text is left out, compared with
    what remains when everybody's newer text is left out; that difference is put onto
    `before`, which still has the lines that our edits changed or removed."""
    theirs = without_ours(raw, author_uuid, low)
    rest = without_ours(raw, author_uuid, low, everyone=True)
    return merge3(rest, before, theirs, True) or theirs


def push_page(nb, page_id, base_text, md, known, force=False):
    """Send one edited page to the reMarkable. Returns a summary, or raises on conflict/error.
    With `force` (after a conflict was settled) the page is taken as it stands and `md` is
    written over it, in formatting steps like any other edit. known["sent_page"] then says
    what the page read before, and what was written."""
    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "--id", nb["id"]], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            raise RuntimeError("download produced no .rmdoc file")
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        page = Path(tmp) / nb["id"] / f"{page_id}.rm"
        known.setdefault("author", None)
        known["author"] = known["author"] or str(uuid.uuid4())
        if page.exists():
            raw = page.read_bytes()
            # The reMarkable must still have the text you edited; otherwise the reMarkable wins.
            STYLE_EXTRA.clear(); STYLE_RAW.clear()
            tree = RM["read_tree"](io.BytesIO(raw))
            current = text_to_markdown(tree.root_text) if tree.root_text is not None else ""
            if force:
                base_text = current
            elif current != base_text:
                raise PageChanged("the page's text changed on the reMarkable", current)
            STYLE_EXTRA.clear(); STYLE_RAW.clear()
            blocks = list(RM["ss"].read_blocks(io.BytesIO(raw)))
        else:
            # A blank page has no file until something is on it: check it still exists in
            # the notebook, then start from an empty page.
            content = next(Path(tmp).glob("*.content"), None)
            ids = [pid for pid, _ in page_order(json.loads(content.read_text()))] if content else []
            if page_id not in ids:
                raise PageChanged("the page is gone on the reMarkable")
            if force:
                base_text = ""
            elif base_text:
                raise PageChanged("the page's text changed on the reMarkable", "")
            STYLE_EXTRA.clear(); STYLE_RAW.clear()
            blocks = rm_writeback.blank_page(RM, known["author"])
        if force:
            md = rm_writeback.defer_formatting(md, base_text)
            known["sent_page"] = {"base": base_text, "md": md}
        clock_was = page_clock(blocks)
        summary = rm_writeback.apply_text(blocks, md, known["author"], STYLE_RAW, RM, base_text)
        if summary is None:
            return None
        known["clock_was"], known["clock_now"] = clock_was, page_clock(blocks)
        out = io.BytesIO()
        RM["ss"].write_blocks(out, blocks)
        edited = Path(tmp) / "edited.rm"
        edited.write_bytes(out.getvalue())
        res = subprocess.run(["rmpatch", nb["id"], f"{nb['id']}/{page_id}.rm={edited}"],
                             capture_output=True, text=True, timeout=300)
        if res.returncode != 0:
            raise RuntimeError(f"rmpatch failed: {res.stderr.strip()[-300:]}")
        return summary


PAGE_NOTE = re.compile(r"Page (\d+)")


def new_page_notes(pdir, known):
    """Page notes made in Obsidian for pages the notebook doesn't have yet ("Page 05.md"
    when the notebook has 4 pages), in number order."""
    names = {info["name"] for info in (known.get("pages") or {}).values()}
    count = known.get("count", len(known.get("pages") or {}))
    found = []
    for path in pdir.glob("Page *.md"):
        m = PAGE_NOTE.fullmatch(path.stem)
        if m and path.stem not in names and int(m.group(1)) > count:
            found.append((int(m.group(1)), path))
    return [p for _, p in sorted(found)]


def next_idx(last):
    """An order key that sorts after `last` (keys are compared as plain strings)."""
    if not last:
        return "ba"
    if last[-1] < "z":
        return last[:-1] + chr(ord(last[-1]) + 1)
    return last + "b"


def add_pages(nb, texts, known):
    """Add pages at the end of a notebook on the reMarkable, one per text, in order.
    Returns the new page ids.

    The page list is a CRDT in the notebook's .content (cPages): every value carries a
    timestamp "author:counter", and "uuids" says which device each author number is.
    The server adds itself as an author (its write-back UUID, the same one its text
    edits use), then adds each page with that author's timestamps, after the last page.
    """
    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "--id", nb["id"]], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            raise RuntimeError("download produced no .rmdoc file")
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        content_file = Path(tmp) / f"{nb['id']}.content"
        content = json.loads(content_file.read_text())
        cp = content.get("cPages")
        if not isinstance(cp, dict) or not isinstance(cp.get("pages"), list):
            raise RuntimeError("this notebook uses an older page list format; add the page on the reMarkable")
        known["author"] = known.get("author") or str(uuid.uuid4())
        authors = cp.setdefault("uuids", [])
        me = next((a["second"] for a in authors if a.get("first") == known["author"]), None)
        if me is None:
            me = max([a.get("second", 0) for a in authors] + [1]) + 1
            authors.append({"first": known["author"], "second": me})

        def clocks(value):
            if isinstance(value, dict):
                stamp = value.get("timestamp")
                if isinstance(stamp, str) and ":" in stamp:
                    yield int(stamp.split(":")[1])
                for v in value.values():
                    yield from clocks(v)
            elif isinstance(value, list):
                for v in value:
                    yield from clocks(v)

        clock = max(clocks(cp), default=0) + 1
        order = page_order(content)
        template = order[-1][1] if order else "Blank"
        last = max((p.get("idx", {}).get("value", "") for p in cp["pages"]), default="")
        entries, new_ids = [], []
        for md in texts:
            page_id = str(uuid.uuid4())
            last = next_idx(last)
            stamp = f"{me}:{clock}"
            clock += 1
            cp["pages"].append({"id": page_id, "idx": {"timestamp": stamp, "value": last},
                                "modifed": str(int(time.time() * 1000)),
                                "template": {"timestamp": stamp, "value": template or "Blank"}})
            new_ids.append(page_id)
            if md.strip():
                STYLE_EXTRA.clear(); STYLE_RAW.clear()
                blocks = rm_writeback.blank_page(RM, known["author"])
                rm_writeback.apply_text(blocks, md, known["author"], STYLE_RAW, RM, "")
                out = io.BytesIO()
                RM["ss"].write_blocks(out, blocks)
                page_file = Path(tmp) / f"new-{page_id}.rm"
                page_file.write_bytes(out.getvalue())
                entries.append(f"{nb['id']}/{page_id}.rm={page_file}")
        content["pageCount"] = len(page_order(content))
        content_file.write_text(json.dumps(content, indent=4))
        res = subprocess.run(["rmpatch", nb["id"], f"{nb['id']}.content={content_file}", *entries],
                             capture_output=True, text=True, timeout=300)
        if res.returncode != 0:
            raise RuntimeError(f"rmpatch failed: {res.stderr.strip()[-300:]}")
        return new_ids


def check_writeback(nb, known):
    """Look for page notes you edited in Obsidian and send them to the reMarkable.
    Returns "waiting" while you may still be typing, so the notebook isn't re-imported
    over your edit; otherwise None."""
    nb_dir = VAULT / known["dir"]
    pdir = pages_dir(nb_dir)
    waiting = False
    for page_id, info in (known.get("pages") or {}).items():
        path = pdir / f"{info['name']}.md"
        if not path.exists():
            continue
        label = f"{nb['folder'] or TOP_LEVEL}/{nb['name']} {info['name']}"
        if info.get("hold"):
            # A conflict on this page is waiting for a choice in the plugin (the copy beside
            # the note is still there). Until then nothing moves either way. After it, the
            # note as chosen is what the reMarkable gets.
            if (VAULT / info["hold"]).is_file():
                continue
            info.pop("hold")
            info["force"] = True
            log(f"{label}: the choice is made; the note goes to the reMarkable")
        raw = path.read_bytes()
        md = note_text(path)
        if md == info["text"] and not info.get("force"):
            info.pop("format_after", None)
            continue
        if info.get("format_after", 0) > time.time():
            waiting = True  # new text is on its way; its bold/italic follows shortly
            continue
        # Only a change to this page's text on the reMarkable is a conflict; ink or other pages
        # changing is not (push_page checks the page's current text right before sending).
        if time.time() - path.stat().st_mtime < WRITEBACK_SETTLE and not info.get("force"):
            waiting = True
            continue
        mode = SETTINGS["values"]["conflicts"]["mode"]
        try:
            base_text = info["text"]
            force = info.pop("force", False)
            try:
                first = rm_writeback.defer_formatting(md, base_text)
                summary = push_page(nb, page_id, base_text, first, known, force=force)
                if force:
                    sent_page = known.pop("sent_page")
                    base_text, first = sent_page["base"], sent_page["md"]
            except PageChanged as e:
                # The page was edited on the reMarkable as well, and the note's edit has not
                # gone there yet. With "join", edits in different places are both kept:
                # the reMarkable's page becomes what the note started from, the joined text
                # becomes the note, and that goes to the reMarkable like any edit made here.
                joined = merge3(base_text, md, e.current, True) if mode == "join" and e.current is not None else None
                if joined is None:
                    raise
                raw = set_note_text(path, joined)
                md, base_text = joined, e.current
                first = rm_writeback.defer_formatting(md, base_text)
                summary = push_page(nb, page_id, base_text, first, known)
                log(f"{label}: edited in both places, in different spots; both are kept")
            # The page the reMarkable may start its next edit from, and the page's id counters
            # around what was written: with these, a page the reMarkable later merges by itself
            # can be told from an ordinary edit (see import_notebook).
            if summary:
                if info.get("clock_from") is None or base_text != info["text"]:
                    info["before"], info["clock_from"] = base_text, known.get("clock_was")
                info["clock_to"] = known.get("clock_now")
            info["text"] = first
            info["written"] = hashlib.sha1(raw).hexdigest()  # this is what the reMarkable now has
            if summary:
                # The reMarkable's copy changed: clear the stamp so this notebook is imported
                # again now, which redraws its page images (otherwise they stay stale).
                known.pop("stamp", None)
            log(f"{label}: sent to the reMarkable ({summary or 'nothing to change'})")
            if first != md:
                info["format_after"] = time.time() + FORMAT_DELAY
                waiting = True
                log(f"{label}: bold/italic for the new text follows in {FORMAT_DELAY:.0f}s")
        except PageChanged as e:
            # Both versions are kept: the reMarkable's goes into the note, the Obsidian one
            # beside it, and settle_conflicts() lists the pair or lets one side win.
            copy = save_obsidian_copy(path)
            if e.current is not None:
                info["text"] = e.current
                info["written"] = hashlib.sha1(set_note_text(path, e.current)).hexdigest()
            for k in ("before", "clock_from", "clock_to", "format_after"):
                info.pop(k, None)
            known.pop("stamp", None)  # re-import the reMarkable's version, with its image
            log(f"{label}: {e} as well; the reMarkable's text is in the note, your version is in {copy.name}")
    # New page notes: added as the next pages, in number order (a skipped number becomes
    # the next page, and its note is renamed to match).
    new = new_page_notes(pdir, known)
    if new and any(time.time() - p.stat().st_mtime < WRITEBACK_SETTLE for p in new):
        return "waiting"
    if new:
        count = known.get("count", len(known.get("pages") or {}))
        names = [f"Page {count + k:02d}" for k in range(1, len(new) + 1)]
        taken = [n for p, n in zip(new, names) if p.stem != n and (pdir / f"{n}.md").exists()]
        if taken:  # never overwrite a note; wait until the notebook is re-imported
            log(f"{nb['name']}: new page notes not added yet ({', '.join(taken)} already exist)")
            known.pop("stamp", None)
            return "waiting" if waiting else None
        raws = [p.read_bytes() for p in new]
        texts = [note_text(p) for p in new]
        firsts = [rm_writeback.defer_formatting(md, "") for md in texts]
        ids = add_pages(nb, firsts, known)
        for path, name, page_id, md, first, raw in zip(new, names, ids, texts, firsts, raws):
            if path.stem != name:
                path.rename(pdir / f"{name}.md")
            known["pages"][page_id] = {"name": name, "text": first,
                                       "written": hashlib.sha1(raw).hexdigest()}
            if first != md:
                known["pages"][page_id]["format_after"] = time.time() + FORMAT_DELAY
            log(f"{nb['folder'] or TOP_LEVEL}/{nb['name']} {name}: new page added on the reMarkable"
                + (f" (from {path.stem})" if path.stem != name else ""))
        known["count"] = count + len(ids)
        if firsts != texts:
            return "waiting"  # keep the notes as you wrote them until the formatting is sent
        known.pop("stamp", None)  # bring the new pages back with their images
    return "waiting" if waiting else None


# ---------- main loop ----------

def edit_ready(state, since):
    """True if a page note in a write-back folder changed after `since` and has been
    still for WRITEBACK_SETTLE seconds."""
    now = time.time()
    for known in state["notebooks"].values():
        folder = known.get("folder")
        if folder is None or not known.get("pages") or not writeback_on({"folder": folder}):
            continue
        if any(0 < info.get("format_after", 0) <= now for info in known["pages"].values()):
            return True  # the next formatting step is due
        pdir = pages_dir(VAULT / known["dir"])
        for path in new_page_notes(pdir, known):
            mtime = path.stat().st_mtime
            if mtime > since and now - mtime >= WRITEBACK_SETTLE:
                return True
        for info in known["pages"].values():
            try:
                mtime = (pdir / f"{info['name']}.md").stat().st_mtime
            except OSError:
                continue
            if mtime > since and now - mtime >= WRITEBACK_SETTLE:
                return True
    return False


def old_layout(known):
    """True if this notebook is still stored in an earlier layout and should be moved."""
    return bool(known.get("dir")) and (known.get("layout") != LAYOUT or known.get("view") != VIEW)


# ---------- Flow 2: vault notes onto the reMarkable ----------
#
# Notes in the vault folders ticked under "Send to the reMarkable" become PDFs on the reMarkable
# in Obsidian/<same folders>. An edit replaces the PDF's content in place, unless you've
# written on it: then your annotated copy is renamed "<name> (ink <date>)" and the new
# version goes next to it. A note that's deleted, or whose folder is unticked, has its
# reMarkable copy moved to Obsidian/Archive/<same folders>.

SEND_ROOT = "Obsidian"
ARCHIVE = f"{SEND_ROOT}/Archive"
SEND_SETTLE = float(os.environ.get("SEND_SETTLE_SECONDS", "10"))
FONTS = os.environ.get("FONTS_DIR", "/app/fonts")


def note_hash(path):
    """The note's text plus the files it embeds, so a changed image counts as an edit."""
    import md_pdf
    text = path.read_text(encoding="utf-8")
    _, used = md_pdf.obsidian_to_markdown(text, VAULT, path.parent, light=True)
    h = hashlib.sha1(text.encode())
    for f in used:
        h.update(f"{f}:{f.stat().st_mtime_ns}".encode())
    size = SETTINGS["values"]["pdf"]["textSize"]
    if size != "medium":                # a changed text size redraws the PDF, like an edit
        h.update(f"text size:{size}".encode())
    return h.hexdigest()


def remarkable_dir(path):
    """Make a reMarkable folder (and its parents) if it isn't there yet."""
    parts = [p for p in path.split("/") if p]
    for k in range(1, len(parts) + 1):
        sub = "/".join(parts[:k])
        if sub not in REMARKABLE["dirs"]:
            rmapi(["mkdir", "/" + sub])
            REMARKABLE["dirs"].add(sub)


def remarkable_annotated(doc_path):
    """True if the reMarkable copy has any pages written on."""
    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "/" + doc_path], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            return False
        with zipfile.ZipFile(archive) as z:
            return any(n.endswith(".rm") for n in z.namelist())


def remarkable_move(doc_path, folder):
    """Move a reMarkable document into `folder`, adding the date if that name is taken there."""
    remarkable_dir(folder)
    name = doc_path.rsplit("/", 1)[-1]
    target = f"{folder}/{name}"
    if target in REMARKABLE["docs"]:
        target = f"{folder}/{name} ({time.strftime('%Y-%m-%d %H%M')})"
    rmapi(["mv", "/" + doc_path, "/" + target])
    REMARKABLE["docs"][target] = REMARKABLE["docs"].pop(doc_path, {})
    return target


def send_note(note, rel, folder, sent):
    import md_pdf
    dest = f"{SEND_ROOT}/{folder}" if folder else SEND_ROOT
    doc_path = f"{dest}/{note.stem}"
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / f"{note.stem}.pdf"
        md_pdf.render(note, VAULT, pdf, FONTS, SETTINGS["values"]["pdf"]["textSize"])
        remarkable_dir(dest)
        known = sent.get(rel)
        if known and known.get("path") in REMARKABLE["docs"]:
            old = known["path"]
            if old != doc_path:          # moved or renamed on the reMarkable: send a fresh copy
                rmapi(["put", str(pdf), "/" + dest])
                what = "sent again (the reMarkable copy was moved)"
            elif remarkable_annotated(old):
                kept = f"{old} (ink {time.strftime('%Y-%m-%d')})"
                rmapi(["mv", "/" + old, "/" + kept])
                REMARKABLE["docs"][kept] = REMARKABLE["docs"].pop(old)
                rmapi(["put", str(pdf), "/" + dest])
                what = f"updated; your annotated copy is now \"{kept.rsplit('/', 1)[-1]}\""
            else:
                rmapi(["put", "--content-only", str(pdf), "/" + dest])
                what = "updated"
        else:
            if doc_path in REMARKABLE["docs"]:   # a document of that name is already there
                remarkable_move(doc_path, ARCHIVE + (f"/{folder}" if folder else ""))
            rmapi(["put", str(pdf), "/" + dest])
            what = "sent"
    REMARKABLE["docs"][doc_path] = {}
    return doc_path, what


# ---------- removing copies, and deletions ----------
#
# Every synced item has an original and a copy: a note and the document made from it on the
# reMarkable, or a notebook and the notes made from it in the vault.
#   - A folder is switched off: its copies are removed.
#   - An original is deleted: its copy is removed.
#   - A copy is deleted: the "copyDeleted" setting decides (keep the original and stop
#     syncing it, bring the copy back, or delete the original too).
# "Removed" means: on the reMarkable, moved to the reMarkable's own trash; in the vault, moved to
# reMarkable/Trash for TRASH_DAYS days. Unless permanent deletion was chosen and agreed to
# in the plugin. A document with handwriting on it is never removed:
# it goes to Obsidian/Archive, as it always has.
#
# Removals that follow from something having disappeared are planned first and carried out
# at the end of the pass. If there are more than REMOVAL_BRAKE of them, they wait for an OK
# from the plugin: a fault (the reMarkable logged out, the vault copy briefly empty) looks just
# like "everything was deleted", and must not empty the other side.

TRASH_DAYS = float(os.environ.get("TRASH_DAYS", "30"))
REMOVAL_BRAKE = int(os.environ.get("REMOVAL_BRAKE", "5"))
REMARKABLE_TRASH = "Obsidian/Trash"             # SEND_ROOT/Trash
VAULT_TRASH = f"{IMPORT_DIR}/Trash"
PLAN = []                                   # {"key", "label", "run"}: this pass's waiting removals
APPROVED = set()                            # ids of plans the plugin said yes to


def removal_permanent():
    d = SETTINGS["values"]["deletions"]
    return d["removal"] == "permanent" and d["agreed"]


def into_trash(state, where, path, origin):
    state.setdefault("trash", []).append(
        {"id": uuid.uuid4().hex[:10], "where": where, "path": path, "from": origin, "at": int(time.time())})


def remove_remarkable_doc(state, path, keep_ink=True):
    """Take a document off the reMarkable's synced folders. Returns what was done, in words."""
    if path not in REMARKABLE["docs"]:
        return "already gone from the reMarkable"
    top = path.split("/", 1)[0]
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    below = folder[len(top):].strip("/") if folder.startswith(top) and top == "Obsidian" else folder
    if keep_ink and remarkable_annotated(path):
        moved = remarkable_move(path, ARCHIVE + (f"/{below}" if below else ""))
        return f"it has your handwriting, so it is kept in {moved.rsplit('/', 1)[0]}"
    if removal_permanent():
        rmapi(["rm", "/" + path])
        REMARKABLE["docs"].pop(path, None)
        return "deleted from the reMarkable"
    # rmapi shows the reMarkable's own trash as the folder /trash: moving a document there is
    # what deleting it on the reMarkable does (it sets the document's parent to "trash").
    rmapi(["mv", "/" + path, "/trash"])
    REMARKABLE["docs"].pop(path, None)
    return "moved to the reMarkable's trash"


def remove_vault_path(state, rel):
    """Take a note, or a notebook's folder of notes, out of the vault."""
    path = VAULT / rel
    if not path.exists():
        return "already gone from the vault"
    if removal_permanent():
        shutil.rmtree(path) if path.is_dir() else path.unlink()
        return "deleted from the vault"
    inside = rel[len(IMPORT_DIR) + 1:] if rel.startswith(IMPORT_DIR + "/") else rel
    target = VAULT / VAULT_TRASH / inside
    if target.exists():
        target = target.with_name(f"{target.stem} ({time.strftime('%Y-%m-%d %H%M')}){target.suffix}")
    ensure_dir(target.parent)
    shutil.move(str(path), str(target))
    if rel.startswith(IMPORT_DIR + "/"):
        # Folders under reMarkable/ that this left empty were only ever there for these notes.
        parent = path.parent
        while parent != VAULT / IMPORT_DIR and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    into_trash(state, "vault", target.relative_to(VAULT).as_posix(), rel)
    return f"moved to {target.parent.relative_to(VAULT).as_posix()} in the vault"


def plan_removal(key, label, run):
    PLAN.append({"key": key, "label": label, "run": run})


def settle_removals(state):
    """Carry out this pass's planned removals, or hold them for an OK if there are many."""
    plan = list(PLAN)
    PLAN.clear()
    if not plan:
        state.pop("waiting", None)
        return
    wid = hashlib.sha1("\n".join(sorted(p["key"] for p in plan)).encode()).hexdigest()[:12]
    if len(plan) > REMOVAL_BRAKE and wid not in APPROVED:
        if (state.get("waiting") or {}).get("id") != wid:
            log(f"Removal: {len(plan)} removals are waiting for your OK in the plugin "
                f"(more than {REMOVAL_BRAKE} at once could be a fault, not your doing)")
        state["waiting"] = {"id": wid, "count": len(plan), "items": [p["label"] for p in plan][:50]}
        return
    for p in plan:
        try:
            log(f"Removal: {p['label']}: {p['run']()}")
        except Exception as e:
            log(f"Removal: {p['label']}: ERROR {e}")
    APPROVED.discard(wid)
    state.pop("waiting", None)


def tidy_remarkable_folders():
    """Remove folders under Obsidian/ on the reMarkable that hold nothing any more. They exist
    only to mirror vault folders, so an empty one is a leftover."""
    if REMARKABLE.get("empty"):
        return
    root = SEND_ROOT + "/"
    for d in sorted((d for d in REMARKABLE["dirs"] if d.startswith(root)), key=lambda d: -d.count("/")):
        inside = d + "/"
        if any(p.startswith(inside) for p in REMARKABLE["docs"]) or any(o.startswith(inside) for o in REMARKABLE["dirs"]):
            continue
        try:
            rmapi(["rm", "/" + d])
            REMARKABLE["dirs"].discard(d)
            log(f"reMarkable: removed the empty folder {d}")
        except Exception as e:
            log(f"reMarkable: could not remove the empty folder {d}: {e}")
            REMARKABLE["dirs"].discard(d)          # do not try again in this pass


def tidy_trash(state, everything=False):
    """Forget trash entries that were moved away by hand, and empty what is older than
    TRASH_DAYS days (or all of it, when asked to from the plugin)."""
    kept = []
    for t in state.get("trash", []):
        if t["where"] == "remarkable" and REMARKABLE.get("empty"):
            kept.append(t)                 # the reMarkable's list cannot be trusted right now
            continue
        there = (t["path"] in REMARKABLE["docs"]) if t["where"] == "remarkable" else (VAULT / t["path"]).exists()
        if not there:
            continue
        if t["where"] == "remarkable":
            # From before the reMarkable's own trash was used: hand it over to that trash now.
            try:
                rmapi(["mv", "/" + t["path"], "/trash"])
                REMARKABLE["docs"].pop(t["path"], None)
                log(f"Trash: {t['path']}: moved to the reMarkable's trash")
                continue
            except Exception as e:
                log(f"Trash: {t['path']}: ERROR {e}")
                kept.append(t)
                continue
        if everything or time.time() - t.get("at", 0) > TRASH_DAYS * 86400:
            try:
                if t["where"] == "remarkable":
                    rmapi(["rm", "/" + t["path"]])
                    REMARKABLE["docs"].pop(t["path"], None)
                else:
                    path = VAULT / t["path"]
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
                log(f"Trash: {t['path']}: deleted for good")
                continue
            except Exception as e:
                log(f"Trash: {t['path']}: ERROR {e}")
        kept.append(t)
    state["trash"] = kept


def handle_requests(state):
    """Do what the plugin asked for, once each. The ids go into the status file, which is
    how the plugin knows it can take the request out of the settings file again."""
    done = state.setdefault("done", [])
    for r in SETTINGS["values"]["requests"]:
        if r["id"] in done:
            continue
        kind, target = r["type"], r.get("target")
        if kind == "allow" and isinstance(target, str):
            APPROVED.add(target)
            log("Removal: allowed from the plugin")
        elif kind == "resume" and isinstance(target, str):
            if r.get("kind") == "notebook" and target in state.get("notebooks", {}):
                log(f"{state['notebooks'][target].get('dir') or target}: syncing again")
                state["notebooks"][target] = {}                   # import it afresh
            elif target in state.get("sent", {}):
                state["sent"][target] = {"hash": "", "path": ""}      # send it afresh
                log(f"Send: {target}: syncing again")
        elif kind == "emptyTrash":
            tidy_trash(state, everything=True)
        elif kind == "switch" and isinstance(target, str) and r.get("to") in ("notebook", "pdf", "toggle"):
            try:
                mode, _ = switch_note(state, target, r["to"])
                log(f"Edit: {target}: {'a notebook' if mode == 'notebook' else 'a document'} on the reMarkable, asked for in Obsidian")
            except Exception as e:                    # ApiError carries the reason in words
                log(f"Edit: {target}: could not be switched: {getattr(e, 'message', None) or e}")
        done.append(r["id"])
    del done[:-50]


def remarkable_has(doc_id):
    return any(n.get("id") == doc_id for n in REMARKABLE["docs"].values())


def send_notes(state):
    """Flow 2: send, update and archive the notes of the ticked vault folders."""
    ticked = ticked_folders("send", SEND_HEADING, state.setdefault("send_folders", {}), vault_folders())
    sent = state.setdefault("sent", {})
    if REMARKABLE.get("empty") and any(k.get("path") for k in sent.values()):
        if not REMARKABLE.get("empty_logged"):
            log("Send: the reMarkable lists no documents at all, though some were sent before. Nothing is sent or "
                "removed until it lists them again (if the reMarkable really was emptied, put one document on it)")
            REMARKABLE["empty_logged"] = True
        return
    REMARKABLE["empty_logged"] = False
    wanted = {}
    for folder in ticked:
        base = VAULT / folder if folder else VAULT
        if not base.is_dir():
            continue
        notes = list(base.glob("*.md"))
        notes += [d / f"{d.name}.md" for d in base.iterdir() if is_note_folder(d)]
        for note in notes:
            rel = note.relative_to(VAULT).as_posix()
            if not rel.startswith(IMPORT_DIR + "/") and not INK_NOTE.search(note.stem):
                wanted[rel] = (note, folder)
    for rel, (note, folder) in sorted(wanted.items()):
        try:
            if time.time() - note.stat().st_mtime < SEND_SETTLE:
                continue  # still being edited
            known = sent.get(rel)
            if known and known.get("dropped"):
                continue  # its reMarkable copy was deleted there and the note is kept unsynced
            if known and known.get("mode") == "notebook" and known.get("path") in REMARKABLE["docs"]:
                continue  # being edited on the reMarkable as a notebook: edit_switch() looks after it
            if known and known.get("path") in REMARKABLE["docs"]:
                known["id"] = REMARKABLE["docs"][known["path"]].get("id") or known.get("id")
            h = note_hash(note)
            if known and known.get("hash") == h and known.get("path") in REMARKABLE["docs"]:
                continue
            if (known and known.get("id") and known.get("path") not in REMARKABLE["docs"]
                    and not remarkable_has(known["id"])):
                # The reMarkable copy is gone, and not merely moved: it was deleted there.
                mode = SETTINGS["values"]["deletions"]["copyDeleted"]
                if mode == "keep":
                    def drop(known=known):
                        known["dropped"] = True
                        return "the note is kept and no longer sent"
                    plan_removal(f"drop:{rel}", f"{rel} (its copy was deleted on the reMarkable)", drop)
                    continue
                if mode == "delete":
                    def gone(rel=rel):
                        sent.pop(rel, None)
                        edit_forget(rel)
                        return remove_vault_path(state, rel)
                    plan_removal(f"note:{rel}", f"{rel} (its copy was deleted on the reMarkable)", gone)
                    continue
            path, what = send_note(note, rel, folder, sent)
            edit_forget(rel)
            sent[rel] = {"hash": h, "path": path}
            log(f"Send: {rel}: {what}")
        except Exception as e:
            log(f"Send: {rel}: ERROR {e}")
        save_state(state)
    for rel in sorted(set(sent) - set(wanted)):
        known = sent[rel]
        path = known.get("path")
        try:
            if known.get("mode") == "notebook" and path in REMARKABLE["docs"]:
                # A notebook may hold edits that have not reached the note: never removed.
                folder = path[len(SEND_ROOT):].rsplit("/", 1)[0].strip("/")
                moved = remarkable_move(path, ARCHIVE + (f"/{folder}" if folder else ""))
                log(f"Send: {rel}: no longer sent; its notebook is now in {moved.rsplit('/', 1)[0]}")
                del sent[rel]
            elif (VAULT / rel).is_file():
                # The note is still there: its folder was switched off. Done at once.
                what = remove_remarkable_doc(state, path) if path else "nothing on the reMarkable"
                log(f"Send: {rel}: no longer sent; the reMarkable copy: {what}")
                del sent[rel]
            else:
                # The note itself is gone (deleted, renamed or moved): planned, see settle_removals().
                def gone(rel=rel, path=path):
                    sent.pop(rel, None)
                    edit_forget(rel)
                    return remove_remarkable_doc(state, path) if path else "nothing on the reMarkable"
                plan_removal(f"copy:{rel}", f"{path or rel} on the reMarkable (the note {rel} is gone)", gone)
        except Exception as e:
            log(f"Send: {rel}: ERROR {e}")
        save_state(state)


# ---------- Flow 2, editing: a sent note as a notebook, and back ----------
#
# A sent note is a PDF: it looks like the note, and it cannot be typed into. The switch in
# the document's menu on the reMarkable (the rMObsidian patch) asks this server, through its
# API, to swap the PDF for a notebook with the note's text, which the reMarkable's keyboard
# can edit. What is typed there goes into the note. The same switch brings the PDF back,
# drawn from the note as it now is.
#
# Without the patch, the reMarkable's own tags do the same, more slowly: tag the document
# "Edit" (on the document, not on a page inside it) for a notebook, remove the tag for
# the PDF. That way round waits for the reMarkable to sync and for the next pass here. A
# notebook made from the menu can be sent back the same way: tag it, then remove the tag.
#
# Tables, images, code and the like cannot live in reMarkable text. rm_convert puts a one-line
# stand-in in their place and puts the original back when the text returns.

EDIT_TAG = os.environ.get("EDIT_TAG", "Edit")
EDIT_DIR = STATE_FILE.parent / "edit"       # the note text each notebook was last in step with
EDIT_KEYS = ("mode", "text", "md", "seen", "tries", "author", "by", "tagged", "fresh", "format_after", "pushed", "before", "bases", "clock_from", "clock_to", "clock_was", "clock_now", "hold", "force")

# A notebook's description as reMarkable software 3.29 writes it for a new one-page notebook.
NOTEBOOK_CONTENT = {
    "coverPageNumber": -1, "customZoomCenterX": 0, "customZoomCenterY": 936,
    "customZoomOrientation": "portrait", "customZoomPageHeight": 1872, "customZoomPageWidth": 1404,
    "customZoomScale": 1, "documentMetadata": {}, "extraMetadata": {}, "fileType": "notebook",
    "fontName": "", "formatVersion": 2, "lineHeight": 100, "orientation": "portrait", "pageCount": 1,
    "pageTags": [], "sizeInBytes": "0", "tags": [], "textAlignment": "justify", "textScale": 1,
    "zoomMode": "bestFit",
}


def edit_base(rel):
    return EDIT_DIR / (hashlib.sha1(rel.encode()).hexdigest() + ".md")


def edit_forget(rel):
    edit_base(rel).unlink(missing_ok=True)


def text_hash(text):
    return hashlib.sha1(text.encode()).hexdigest()


def same_words(a, b):
    """Equal apart from bold and italic marks (see rm_convert.key)."""
    return [rm_convert.key(x) for x in a.split("\n")] == [rm_convert.key(x) for x in b.split("\n")]


def page_with_text(remarkable_md, author):
    """The bytes of a new page holding this text."""
    STYLE_EXTRA.clear(); STYLE_RAW.clear()
    blocks = rm_writeback.blank_page(RM, author)
    if remarkable_md.strip():
        rm_writeback.apply_text(blocks, remarkable_md, author, STYLE_RAW, RM, "")
    out = io.BytesIO()
    RM["ss"].write_blocks(out, blocks)
    return out.getvalue()


def page_text(raw):
    """(typed text as Markdown, has ink) of one page."""
    STYLE_EXTRA.clear(); STYLE_RAW.clear()
    tree = RM["read_tree"](io.BytesIO(raw))
    text = text_to_markdown(tree.root_text) if tree.root_text is not None else ""
    return text, has_ink(tree.root)


def shown_text(remarkable_md):
    """What the reMarkable shows for this text when nothing was edited: built and read back, so
    bullets, numbers and indents are spelled the way the reMarkable spells them."""
    return page_text(page_with_text(remarkable_md, str(uuid.uuid4())))[0]


def notebook_archive(name, remarkable_md, author, tagged):
    """A one-page notebook with typed text, as .rmdoc bytes. `tagged` puts the Edit tag on
    it, for a switch that was asked for with a tag (removing it switches back)."""
    doc_id, page_id = str(uuid.uuid4()), str(uuid.uuid4())
    now = int(time.time() * 1000)
    page = page_with_text(remarkable_md, author)
    content = dict(NOTEBOOK_CONTENT)
    content["cPages"] = {
        "lastOpened": {"timestamp": "0:0", "value": ""},
        "original": {"timestamp": "0:0", "value": -1},
        "pages": [{"id": page_id, "idx": {"timestamp": "1:2", "value": "ba"}, "modifed": str(now),
                   "template": {"timestamp": "1:2", "value": "Blank"}}],
        "uuids": [{"first": author, "second": 1}],
    }
    content["tags"] = [{"name": EDIT_TAG, "timestamp": now}] if tagged else []
    content["sizeInBytes"] = str(len(page))
    metadata = {"createdTime": str(now), "lastModified": str(now), "lastOpened": "0", "lastOpenedPage": 0,
                "new": False, "parent": "", "pinned": False, "source": "", "type": "DocumentType",
                "visibleName": name}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{doc_id}.content", json.dumps(content, indent=4))
        z.writestr(f"{doc_id}.metadata", json.dumps(metadata, indent=4))
        z.writestr(f"{doc_id}/{page_id}.rm", page)
    return out.getvalue()


def fetch_doc(node):
    """A reMarkable document's parts: {"content": dict, "files": {name: bytes}, "id": document id}."""
    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "--id", node["id"]], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            raise RuntimeError("download produced no .rmdoc file")
        with zipfile.ZipFile(archive) as z:
            files = {n: z.read(n) for n in z.namelist()}
    name = next((n for n in files if n.endswith(".content")), None)
    if name is None:
        raise RuntimeError("the document has no description file")
    return {"content": json.loads(files[name]), "files": files, "id": name[:-len(".content")]}


def edit_tagged(content):
    """True if the document, or any page in it, carries the Edit tag."""
    names = [t.get("name") for t in (content.get("tags") or []) + (content.get("pageTags") or [])]
    return EDIT_TAG in names


def to_notebook(rel, note, known, doc, by="tag"):
    """Swap the PDF on the reMarkable for a notebook holding the note's text. `by` is how it
    was asked for: "tag" or "menu"."""
    md = note.read_text(encoding="utf-8")
    remarkable_md = rm_convert.remarkable_text(md)
    old = known["path"]
    dest, name = old.rsplit("/", 1)
    known["author"] = known.get("author") or str(uuid.uuid4())
    # The reMarkable shows bold and italic only on words it already has (see
    # rm_writeback.defer_formatting), so the notebook starts with the words alone and the
    # formatting follows in edit_sync(), a step at a time.
    first = rm_writeback.defer_formatting(remarkable_md, "")
    archive = notebook_archive(name, first, known["author"], by == "tag")   # built before anything is removed
    if any(n.endswith(".rm") for n in doc["files"]):                  # written on: keep it
        kept = f"{old} (ink {time.strftime('%Y-%m-%d %H%M')})"
        rmapi(["mv", "/" + old, "/" + kept])
        REMARKABLE["docs"][kept] = REMARKABLE["docs"].pop(old)
        note_kept = f'; your annotated PDF is now "{kept.rsplit("/", 1)[-1]}"'
    else:
        rmapi(["rm", "/" + old])
        REMARKABLE["docs"].pop(old, None)
        note_kept = ""
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / f"{name}.rmdoc"
        file.write_bytes(archive)
        rmapi(["put", str(file), "/" + dest])
    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    edit_base(rel).write_text(md, encoding="utf-8")
    known.update(mode="notebook", by=by, tagged=by == "tag", text=None, fresh=True, md=text_hash(md),
                 seen="", tries=0)
    known["pushed"] = shown_text(first)
    if first != remarkable_md:
        known["format_after"] = time.time() + FORMAT_DELAY
    REMARKABLE["docs"][old] = {}       # there again under the same name; its id comes with the next listing
    stand_ins = sum(1 for p in rm_convert.split(md)[1] if p["kind"] != "text")
    log(f"Edit: {rel}: now a notebook on the reMarkable ({stand_ins} table(s), image(s) or other blocks "
        f"shown as stand-ins){note_kept}")


def to_pdf(rel, note, known, sent, doc, ink):
    """Swap the notebook on the reMarkable for the PDF, drawn from the note as it is now."""
    path = known["path"]
    dest = path.rsplit("/", 1)[0]
    folder = dest[len(SEND_ROOT):].strip("/")
    if ink:                                                          # drawn on: keep it
        kept = f"{path} (notebook {time.strftime('%Y-%m-%d %H%M')})"
        rmapi(["mv", "/" + path, "/" + kept])
        REMARKABLE["docs"][kept] = REMARKABLE["docs"].pop(path)
        note_kept = f'; the notebook had ink and is kept as "{kept.rsplit("/", 1)[-1]}"'
    else:
        rmapi(["rm", "/" + path])
        REMARKABLE["docs"].pop(path, None)
        note_kept = ""
    for k in EDIT_KEYS:
        known.pop(k, None)
    known["hash"] = ""             # if the next step fails, send_notes() sends the PDF again
    new_path, _ = send_note(note, rel, folder, sent)
    known.update(hash=note_hash(note), path=new_path)
    edit_forget(rel)
    log(f"Edit: {rel}: a PDF again{note_kept}")


def merge3(base, ours, theirs, fresh=True):
    """Join two edits of the same text. `base` is what both started from, `ours` the Obsidian
    side, `theirs` the reMarkable's (all as the reMarkable spells them). Lines may have been added
    or removed on either side. Returns the joined text, or None when both changed the same
    place in different ways.

    Words decide what changed; bold and italic alone follow rm_convert.edited_line()."""
    B, O, T = base.split("\n"), ours.split("\n"), theirs.split("\n")
    key = rm_convert.key
    kb, ko, kt = [key(l) for l in B], [key(l) for l in O], [key(l) for l in T]

    def changes(kx, X):
        hunks, same = [], {}
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, kb, kx, autojunk=False).get_opcodes():
            if tag == "equal":
                same.update({i1 + k: j1 + k for k in range(i2 - i1)})
            else:
                hunks.append((i1, i2, X[j1:j2]))
        return hunks, same

    ho, same_o = changes(ko, O)
    ht, same_t = changes(kt, T)
    drop_o, drop_t = set(), set()
    for x, (a1, a2, ra) in enumerate(ho):
        for y, (b1, b2, rb) in enumerate(ht):
            touching = (a1 < b2 and b1 < a2) or (a1 == b1 and (a1 == a2 or b1 == b2)) \
                or (a1 == a2 and b1 < a1 < b2) or (b1 == b2 and a1 < b1 < a2)
            if not touching:
                continue
            if (a1, a2) == (b1, b2) and [key(l) for l in ra] == [key(l) for l in rb]:
                drop_o.add(x)                              # the same change on both sides
            else:
                return None
    hunks = sorted([h for x, h in enumerate(ho) if x not in drop_o] + [h for y, h in enumerate(ht) if y not in drop_t],
                   key=lambda h: (h[0], h[0] != h[1]))     # at one place, added lines come first
    out, i = [], 0
    for start, end, lines in hunks:
        while i < start:
            out.append(pick(B, O, T, same_o, same_t, i, fresh))
            i += 1
        out.extend(lines)
        i = max(i, end)
    while i < len(B):
        out.append(pick(B, O, T, same_o, same_t, i, fresh))
        i += 1
    return "\n".join(out)


def pick(B, O, T, same_o, same_t, i, fresh):
    """A line neither side changed in words: the reMarkable's if it changed bold or italic there."""
    ol = O[same_o[i]] if i in same_o else B[i]
    tl = T[same_t[i]] if i in same_t else B[i]
    return tl if tl != B[i] and ol == B[i] and rm_convert.edited_line(B[i], tl, fresh) else ol


def edit_sync(rel, note, known, node, stamp, sent, back=False):
    """Keep a note and its notebook in step. Switch back to the PDF when asked to (`back`),
    or when a notebook that was asked for with a tag has lost that tag."""
    md_now = note.read_text(encoding="utf-8")
    if known.get("hold"):
        # A conflict on this note is waiting for a choice in the plugin (the copy beside
        # the note is still there). Until then nothing moves either way. After it, the note
        # as chosen is what the reMarkable gets.
        if (VAULT / known["hold"]).is_file() and not back:
            return
        known.pop("hold", None)
        known.update(force=True, md="", tries=0)
        log(f"Edit: {rel}: the choice is made; the note goes to the reMarkable")
    if (not back and known.get("seen") == stamp and known.get("md") == text_hash(md_now)
            and not known.get("format_after")):
        return
    doc = fetch_doc(node)
    pages = [pid for pid, _ in page_order(doc["content"])]
    texts, ink = [], False
    for pid in pages:
        raw = doc["files"].get(f"{doc['id']}/{pid}.rm")
        text, drawn = page_text(raw) if raw else ("", False)
        texts.append(text)
        ink = ink or drawn
    while len(texts) > 1 and not texts[-1].strip():
        texts.pop()                                   # empty pages at the end add nothing
    text = "\n".join(texts)
    base = edit_base(rel)
    md_base = base.read_text(encoding="utf-8") if base.exists() else md_now
    sent_text = shown_text(rm_convert.remarkable_text(md_base))     # the page as the server last wrote it
    pieces = len(rm_convert.split(md_base)[1])

    # "text" is the reMarkable's own text at the last look. It is empty right after the server
    # wrote the page (when it was made, or after an edit in Obsidian or a formatting step
    # was sent): then the page is compared with exactly what the server wrote ("pushed").
    # Marks missing from that are the reMarkable dropping them; marks added to it, or changed
    # words, are an edit made on the reMarkable in the meantime and go to the note.
    last = known.get("text")
    if last is not None and len(last.split("\n")) != pieces:
        last = None                                   # out of step: compare with what was sent
    stamp_moved = known.get("seen") not in ("", None, stamp)
    wrote = last
    if last is None:
        wrote = known.get("pushed")
        if wrote is None or len(wrote.split("\n")) != pieces:
            wrote = sent_text
    fresh = True if last is None else known.get("fresh", True)
    forced = known.pop("force", False)
    if forced:
        # After a conflict was settled: the reMarkable's page is taken as it stands and the
        # note is written over it, whatever the page holds.
        known.pop("bases", None)
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text(md_now, encoding="utf-8")
        md_base, last, wrote, fresh = md_now, text, text, False
        known.update(text=text, pushed=text)

    # The reMarkable merges by itself: when it comes back with edits of its own and finds
    # Obsidian's in the cloud, it combines the two and uploads one page. That page looks
    # like an ordinary edit, but its id counters give it away: text the reMarkable wrote
    # without having seen ours carries counters no higher than ours. With "always ask",
    # the two sides are taken apart again and shown, instead of the merge being accepted.
    if (not back and known.get("bases") and text != wrote and SETTINGS["values"]["conflicts"]["mode"] == "ask"
            and not (len(texts) == 1 and pages and known.get("clock_from") is not None and known.get("clock_to") is not None)):
        log(f"Edit: {rel}: the reMarkable's page after Obsidian's edits could not be judged (pages {len(texts)}, "
            f"counters {known.get('clock_from')} and {known.get('clock_to')})")
    if (not back and known.get("bases") and text != wrote and len(texts) == 1 and pages
            and SETTINGS["values"]["conflicts"]["mode"] == "ask"
            and known.get("clock_from") is not None and known.get("clock_to") is not None):
        raw = doc["files"].get(f"{doc['id']}/{pages[0]}.rm")
        newer = apart_ids(raw, known.get("author") or "", known["clock_from"], None) if raw else []
        made = [c for c in newer if c <= known["clock_to"]]
        # One line of numbers per page that arrives after Obsidian's edits: how this was judged.
        log(f"Edit: {rel}: the reMarkable's page after Obsidian's edits: its new text has counters "
            f"{(str(newer[0]) + ' to ' + str(newer[-1])) if newer else 'none'}; the page stood at {known['clock_from']} "
            f"before Obsidian's edits and at {known['clock_to']} after; {len(made)} of {len(newer)} written apart")
        remarkable_only = None
        if made:
            try:
                remarkable_only = remarkable_side(raw, known.get("author") or "", known["clock_from"], known["bases"][0])
            except Exception as e:
                log(f"Edit: {rel}: the reMarkable's own side could not be read out of the merged page ({e})")
        if made and remarkable_only is not None and same_words(remarkable_only, text):
            log(f"Edit: {rel}: the merged page holds nothing of Obsidian's beyond the reMarkable's own text; nothing to ask")
        if remarkable_only is not None and not same_words(remarkable_only, text):
            try:
                new_note = rm_convert.merge(md_base, wrote, remarkable_only, True)
            except Exception as e:
                new_note = None
                log(f"Edit: {rel}: the reMarkable's own side could not be put into the note ({e})")
            if new_note is None:
                log(f"Edit: {rel}: the reMarkable's own side reads the same as Obsidian's; nothing to ask")
            if new_note is not None:
                copy = save_obsidian_copy(note)           # the Obsidian side, as the note has it now
                note.write_text(new_note, encoding="utf-8")
                base.parent.mkdir(parents=True, exist_ok=True)
                base.write_text(new_note, encoding="utf-8")
                for k in ("bases", "clock_from", "clock_to", "format_after"):
                    known.pop(k, None)
                known.update(text=None, pushed=text, fresh=False, md=text_hash(new_note), tries=99,
                             seen=stamp, hold=copy.relative_to(VAULT).as_posix())
                log(f"Edit: {rel}: edited on the reMarkable and in Obsidian while the two were apart (the reMarkable wrote "
                    f"with counters {made[0]} to {made[-1]}, ours reach {known.get('clock_now')}); the reMarkable's own "
                    f"edits are in the note, your Obsidian version is saved as {copy.name}")
                return

    # A page from the reMarkable arrives after edits from Obsidian were written to the cloud.
    # The reMarkable may not have had them: it was offline, or it had the notebook open and
    # saved its own copy over ours. "bases" holds the pages the reMarkable may have started
    # from: its own last one, then each one written since. The page it is nearest to is
    # taken as its starting point. If that is the newest one, this is an ordinary edit.
    # If it is an older one, the reMarkable's edit and Obsidian's are joined; only when both
    # changed the same place in different ways is it a conflict.
    bases, stale = known.get("bases") or [], False
    if bases and text != wrote:
        known.pop("bases", None)
        words = "\n".join(rm_convert.key(l) for l in text.split("\n"))
        nearness = lambda page: difflib.SequenceMatcher(
            None, "\n".join(rm_convert.key(l) for l in page.split("\n")), words, autojunk=False).ratio()
        start = max(reversed(bases + [wrote]), key=nearness)          # the newest of equals
        stale = start != wrote
    if forced:
        new_md = None                                 # nothing is read from the reMarkable's page this time
    elif stale:
        joined = merge3(start, wrote, text, True)
        if joined is not None and SETTINGS["values"]["conflicts"]["mode"] == "ask" and not same_words(start, text):
            joined = None                             # both sides changed: asked about, not joined
        if joined is None:
            copy = save_obsidian_copy(note)
            log(f"Edit: {rel}: edited here and on the reMarkable while the two were apart; the reMarkable's text is kept, "
                f"your Obsidian version is saved as {copy.name}")
            new_md = rm_convert.merge(md_base, wrote, text, True)
        else:
            new_md = rm_convert.merge(md_base, wrote, joined, True)
            if not same_words(joined, text):
                # The reMarkable's page lacks something Obsidian wrote: it goes there again.
                log(f"Edit: {rel}: the reMarkable's page did not have Obsidian's last edit; "
                    + ("both edits are kept" if new_md is not None else "it is sent again"))
                if new_md is None:
                    known.update(text=text, fresh=False, md="")
    elif last is None:
        new_md = rm_convert.merge(md_base, wrote, text, True)
        if new_md is None:
            known.update(text=text, fresh=True)
    else:
        new_md = rm_convert.merge(md_base, last, text, fresh)

    if new_md is not None:
        # Edited on the reMarkable. The edit is applied to the note the notebook was in step with.
        if md_now != md_base and not stale:
            # The note changed in Obsidian too, and that change has not gone to the reMarkable.
            now_shown = shown_text(rm_convert.remarkable_text(md_now))
            both = merge3(wrote, now_shown, text, fresh) if SETTINGS["values"]["conflicts"]["mode"] != "ask" else None
            merged = rm_convert.merge(md_now, now_shown, both, True) if both is not None else None
            if both is not None:
                new_md = merged if merged is not None else md_now
                log(f"Edit: {rel}: edited in both places, in different spots; both are kept")
            else:                                     # the same lines: the reMarkable wins
                copy = save_obsidian_copy(note)
                log(f"Edit: {rel}: edited in both places; the reMarkable's text is kept, "
                    f"your Obsidian version is saved as {copy.name}")
        note.write_text(new_md, encoding="utf-8")
        md_now = new_md
        log(f"Edit: {rel}: the reMarkable's edits are in the note")
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text(md_now, encoding="utf-8")
        # The reMarkable's version stands: nothing is sent over it (tries is used up). The one
        # exception: the note now holds a block whose stand-in was deleted on the reMarkable;
        # an empty "md" has the next pass send that stand-in back.
        settled = same_words(text, shown_text(rm_convert.remarkable_text(md_now)))
        # Formatting steps that were still on their way to other lines carry on.
        waiting = bool(known.get("format_after")) and known.get("tries", 0) < 6
        known.update(text=text, fresh=False, md=text_hash(md_now) if settled else "",
                     tries=known.get("tries", 0) if waiting else 99)
    # After a join, the note holds more than the reMarkable's page (Obsidian's edit that the
    # reMarkable never had): it is sent to the reMarkable in this same pass, so that the page is
    # not mistaken later for the reMarkable having undone it.
    resend = stale and new_md is not None and known.get("md") == ""
    if new_md is None or resend:
        if new_md is None and last is not None:
            if text != last:
                known.update(text=text, fresh=False)  # the reMarkable dropped marks it was sent
            elif stamp_moved:
                known["fresh"] = False                # the reMarkable has had the page and kept it
        if len(texts) == 1 and pages:
            # Send what changed in Obsidian, or formatting that has not arrived yet. It goes
            # in steps (new words, then bold, then italic), FORMAT_DELAY seconds apart, so
            # the reMarkable has each step before the next arrives.
            remarkable_md = rm_convert.remarkable_text(md_now)
            want = shown_text(remarkable_md)
            md_changed = known.get("md") != text_hash(md_now)
            if text == want or not (md_changed or known.get("tries", 0) < 6):
                known.pop("format_after", None)
            elif md_changed or time.time() >= known.get("format_after", 0):
                step = rm_writeback.defer_formatting(remarkable_md, text)
                summary = push_page({"id": node["id"]}, pages[0], text, step, known)
                known["tries"] = 0 if md_changed else known.get("tries", 0) + 1
                known["format_after"] = time.time() + FORMAT_DELAY
                # The pages the reMarkable may start its next edit from: its own last one, then
                # each one written to the cloud since (it may or may not have fetched them).
                if not known.get("bases") or text != known.get("pushed"):
                    known["bases"] = [text]
                    known["clock_from"] = known.get("clock_was")   # the page's clock as the reMarkable left it
                else:
                    known["bases"] = (known["bases"] + [text])[-6:]
                    if known.get("clock_from") is None:            # pages remembered by an older version
                        known["clock_from"] = known.get("clock_was")
                known["clock_to"] = known.get("clock_now")
                known["pushed"] = shown_text(step)
                if summary:
                    known.update(text=None, fresh=True)   # look again before judging anything
                    log(f"Edit: {rel}: sent to the reMarkable ({summary})"
                        + ("; bold and italic follow" if step != remarkable_md else ""))
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text(md_now, encoding="utf-8")
        known["md"] = text_hash(md_now)
    known["seen"] = stamp
    # Asked to go back; or the notebook carried the Edit tag, by whatever way, and lost it.
    has_tag = edit_tagged(doc["content"])
    if back or (known.get("tagged") and not has_tag):
        to_pdf(rel, note, known, sent, doc, ink)
    elif has_tag:
        known["tagged"] = True


def edit_switch(state):
    """Look at every sent note's reMarkable copy: switch tagged PDFs to notebooks, keep notebooks
    and notes in step, and switch back when the tag is removed."""
    sent = state.get("sent", {})
    for rel, known in sorted(sent.items()):
        note = VAULT / rel
        path = known.get("path")
        node = REMARKABLE["docs"].get(path)
        if not note.is_file() or not node or not node.get("id"):
            if known.get("mode") == "notebook" and path not in REMARKABLE["docs"]:
                for k in EDIT_KEYS:                   # the notebook was deleted on the reMarkable
                    known.pop(k, None)
                known["hash"] = ""                    # send_notes() sends the PDF again
                edit_forget(rel)
                log(f"Edit: {rel}: its notebook is gone from the reMarkable; the PDF will be sent again")
                save_state(state)
            continue
        stamp = f"{node.get('version')}|{node.get('modifiedClient')}"
        try:
            if known.get("mode") == "notebook":
                edit_sync(rel, note, known, node, stamp, sent)
            elif known.get("seen") != stamp:
                doc = fetch_doc(node)
                known["seen"] = stamp
                if edit_tagged(doc["content"]):
                    to_notebook(rel, note, known, doc)
        except LookupError as e:
            log(f"Edit: {rel}: waiting ({e})")
        except Exception as e:
            log(f"Edit: {rel}: ERROR {e}")
        save_state(state)


# ---------- API: the reMarkable asks for a switch ----------
#
# One small HTTP API, for the menu switch on the reMarkable. Requests carry the token from
# RMOBSIDIAN_API_TOKEN ("Authorization: Bearer ..."); without a token of 32 characters or
# more the API stays off. It is meant to sit behind the reverse proxy, on the tailnet.
#
#   GET  /api/health                      {"ok": true}; no token needed
#   POST /api/switch {"id", "to"}         id: the reMarkable's document id
#                                         to: "notebook", "pdf" or "toggle"
#                                         -> {"ok": true, "mode": "notebook" | "pdf", "message": ...}

API_PORT = int(os.environ.get("API_PORT", "8080"))
API_TOKEN = os.environ.get("RMOBSIDIAN_API_TOKEN", "")
LOCK = threading.RLock()            # one thing at a time: a pass of the loop, or an API request
LIVE = {}                           # "state": the loop's state, once it has started


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def switch_note(state, rel, to):
    """Switch a sent note between document and notebook on the reMarkable. Returns (mode,
    message). The caller holds LOCK and has a fresh list of the reMarkable."""
    sent = state.get("sent", {})
    known, note = sent.get(rel), VAULT / rel
    if known is None or known.get("dropped"):
        raise ApiError(404, "this note is not being sent to the reMarkable")
    node = REMARKABLE["docs"].get(known.get("path"))
    if node is None or not node.get("id"):
        raise ApiError(404, "the reMarkable does not have this note yet; try again after its next sync")
    if not note.is_file():
        raise ApiError(404, "the note is no longer in the vault")
    is_notebook = known.get("mode") == "notebook"
    want = ("pdf" if is_notebook else "notebook") if to == "toggle" else to
    try:
        if want == "notebook" and not is_notebook:
            to_notebook(rel, note, known, fetch_doc(node), by="menu")
        elif want == "pdf" and is_notebook:
            stamp = f"{node.get('version')}|{node.get('modifiedClient')}"
            edit_sync(rel, note, known, node, stamp, sent, back=True)
        else:
            return want, f"already a {'notebook' if is_notebook else 'PDF'}"
    finally:
        save_state(state)
    return want, "close the document; the reMarkable brings the new one at its next sync"


def api_switch(doc_id, to):
    """Switch the sent note behind a reMarkable document. Returns (mode, message)."""
    if to not in ("notebook", "pdf", "toggle"):
        raise ApiError(400, '"to" must be "notebook", "pdf" or "toggle"')
    state = LIVE.get("state")
    if state is None:
        raise ApiError(503, "the server is still starting; try again in a moment")
    with LOCK:
        list_remarkable()
        path = next((p for p, n in REMARKABLE["docs"].items() if n.get("id") == doc_id), None)
        if path is None:
            raise ApiError(404, "the server has not seen this document yet; let the reMarkable sync and try again")
        rel = next((r for r, k in state.get("sent", {}).items() if k.get("path") == path), None)
        if rel is None:
            raise ApiError(404, "this document is not a note sent from Obsidian")
        return switch_note(state, rel, to)


def start_api():
    if len(API_TOKEN) < 32:
        log("API: off (set RMOBSIDIAN_API_TOKEN, 32 characters or more, to turn it on)")
        return
    import hmac
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "rmobsidian"

        def log_message(self, *args):
            pass

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            given = self.headers.get("Authorization", "")
            return hmac.compare_digest(given.encode(), f"Bearer {API_TOKEN}".encode())

        def do_GET(self):
            if self.path.split("?")[0] == "/api/health":
                return self.reply(200, {"ok": True})
            self.reply(404, {"ok": False, "error": "no such address"})

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if 0 < length <= 65536 else b""
                if not self.allowed():
                    raise ApiError(401, "missing or wrong token")
                if self.path.split("?")[0] != "/api/switch":
                    raise ApiError(404, "no such address")
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    raise ApiError(400, "the request is not JSON")
                doc_id, to = body.get("id"), body.get("to", "toggle")
                if not isinstance(doc_id, str) or not doc_id:
                    raise ApiError(400, '"id" is missing')
                mode, message = api_switch(doc_id, to)
                self.reply(200, {"ok": True, "mode": mode, "message": message})
            except ApiError as e:
                self.reply(e.status, {"ok": False, "error": e.message})
            except Exception as e:
                log(f"API: ERROR {e}")
                self.reply(500, {"ok": False, "error": str(e)[:200]})

    server = ThreadingHTTPServer(("0.0.0.0", API_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"API: listening on port {API_PORT} inside the container")


# ---------- Flow 2, back: ink on sent PDFs ----------
#
# When you write on a PDF under Obsidian/ on the reMarkable, the pages you wrote on come back
# as "<name> (ink).md": each page's PDF with your ink on top. The original note is moved
# into a folder of its own name so both sit together: "Trip/Trip.md", "Trip/Trip (ink).md".
# Their images sit out of sight in reMarkable/Ink/<same folders>/. The server owns these
# notes, redraws them whenever the reMarkable copy changes, and never sends them back.

INK_DIR = f"{IMPORT_DIR}/Ink"
INK_SUFFIX = re.compile(r" \(ink [^)]*\)$")
INK_NOTE = re.compile(r" \(ink( [^)]*)?\)$")   # "<name> (ink)" and "<name> (ink <date>)"
INK_VERSION = 4  # 2: next to the original; 3: shared folder; 4: PDF placement and highlight colours measured


def pdf_pages(content):
    """[(page id, PDF page index or None)] in order. Pages you added on the reMarkable have
    no PDF page behind them."""
    cpages = (content.get("cPages") or {}).get("pages") or []
    if cpages:
        cpages = sorted(cpages, key=lambda p: (p.get("idx") or {}).get("value", ""))
        return [(p["id"], (p.get("redir") or {}).get("value")) for p in cpages if not p.get("deleted")]
    return [(pid, i) for i, pid in enumerate(content.get("pages") or [])]


# Measured against a reMarkable screenshot (Paper Pro Move, 3.29): the reMarkable lays a PDF
# page 0.4% larger than the 817-unit page width and about 1 unit lower, so the ink lands
# on the same words only with this scale and offset.
PDF_SCALE = float(os.environ.get("INK_PDF_SCALE", "1.004"))
PDF_OFFSET_Y = float(os.environ.get("INK_PDF_OFFSET_Y", "1.0"))


def pdf_background(pdf, index, box):
    """The PDF page as an <image> in the SVG's own units, placed where the reMarkable shows
    it under the ink. An inlined PNG, so the SVG works on its own."""
    import base64
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    page = doc[index]
    w, h = page.get_size()
    # the reMarkable's own screen width (954 px), in 32 colours: sharp text at a small size
    img = page.render(scale=954 / w).to_pil().convert("RGB").quantize(colors=32)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    s = RM["svg"].SCALE
    width = PAGE_WIDTH * PDF_SCALE
    height = width * h / w
    data = base64.b64encode(buf.getvalue()).decode()
    return (f'<image x="{-width / 2 * s:.3f}" y="{PDF_OFFSET_Y * s:.3f}" width="{width * s:.3f}" '
            f'height="{height * s:.3f}" preserveAspectRatio="none" href="data:image/png;base64,{data}"/>')


def ink_page_svg(tree, pdf, index):
    svg = page_svg(tree, "Blank")
    if pdf is None or index is None:
        return svg
    m = re.search(r'<rect x="[^"]*" y="[^"]*" width="[^"]*" height="[^"]*" fill="white"/>', svg)
    return svg[:m.end()] + pdf_background(pdf, index, None) + svg[m.end():]


def import_ink(path, node, sent):
    """Redraw the Ink note of one reMarkable PDF. Returns the vault files it wrote."""
    rel_folder = path[len(SEND_ROOT) + 1:].rsplit("/", 1)
    folder, name = (rel_folder[0], rel_folder[1]) if len(rel_folder) == 2 else ("", rel_folder[0])
    old_dir = VAULT / INK_DIR / folder if folder else VAULT / INK_DIR
    (old_dir / f"{safe_name(name)}.md").unlink(missing_ok=True)   # where version 1 put it
    if folder == "Archive" or folder.startswith("Archive/"):
        folder = folder[len("Archive"):].strip("/")   # archived: still next to the original
    parent = VAULT / folder if folder else VAULT
    original = INK_SUFFIX.sub("", name)
    note_name = name if INK_NOTE.search(name) else f"{name} (ink)"
    (parent / f"{safe_name(note_name)}.md").unlink(missing_ok=True)   # where version 2 put it
    note_dir = parent / safe_name(original)        # one folder for the note and its ink
    note = ink_home(note_dir, safe_name(note_name))
    idir = old_dir / f"{safe_name(name)} Images"
    pages = []
    with tempfile.TemporaryDirectory() as tmp:
        rmapi(["get", "--id", node["id"]], cwd=tmp)
        archive = next(Path(tmp).glob("*.rmdoc"), None)
        if archive is None:
            raise RuntimeError("download produced no .rmdoc file")
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        content = json.loads((Path(tmp) / f"{node['id']}.content").read_text())
        pdf = Path(tmp) / f"{node['id']}.pdf"
        for n, (pid, index) in enumerate(pdf_pages(content), start=1):
            rm = Path(tmp) / node["id"] / f"{pid}.rm"
            if not rm.exists():
                continue
            STYLE_EXTRA.clear(); STYLE_RAW.clear()
            with open(rm, "rb") as fh:
                tree = RM["read_tree"](fh)
            if not has_ink(tree.root):
                continue
            svg = ink_page_svg(tree, pdf if pdf.exists() else None, index)
            pages.append((n, svg))
    if not pages:
        for f in [note, *idir.glob("*.svg")] if idir.exists() else [note]:
            f.unlink(missing_ok=True)
        return []
    ensure_dir(idir)
    ensure_dir(note.parent)
    source = next((r for r, v in sent.items() if v.get("path") == path or
                   v.get("path", "").rsplit("/", 1)[-1] == original), None)
    source = move_into_folder(source, note_dir, sent)
    link = f"[[{source[:-3]}|{original}]]" if source else original
    files, body = [], [f"Your writing on the reMarkable copy of {link}. "
                       "Redrawn when that copy changes, so edit the original note instead.\n"]
    keep = set()
    for n, svg in pages:
        img = idir / f"Page {n:02d}-{hashlib.sha1(svg.encode()).hexdigest()[:8]}.svg"
        write_if_changed(img, svg)
        keep.add(img)
        rel = img.relative_to(VAULT).as_posix()
        files.append(rel)
        body.append(f"### Page {n}\n![[{rel}]]\n")
    for old in idir.glob("*.svg"):
        if old not in keep:
            old.unlink()
    write_if_changed(note, "\n".join(body))
    files.append(note.relative_to(VAULT).as_posix())
    return files


INK_SUB = "Ink"   # inside a note folder, once it holds more than one ink note


def ink_home(note_dir, stem):
    """Where an ink note lives: in the note folder's Ink/ subfolder if it is already there,
    otherwise directly in the note folder (tidy_ink moves them once there are several)."""
    nested = note_dir / INK_SUB / f"{stem}.md"
    return nested if nested.exists() else note_dir / f"{stem}.md"


def tidy_ink(state):
    """One ink note sits next to its original. Two or more go together into an Ink/
    subfolder of the note folder, and back out again when only one is left."""
    ink = state.get("ink", {})
    dirs = set()
    for entry in ink.values():
        for f in entry.get("files", []):
            if f.endswith(".md"):
                d = (VAULT / f).parent
                dirs.add(d.parent if d.name == INK_SUB else d)
    moved = {}
    for d in sorted(dirs):
        sub = d / INK_SUB
        flat = [f for f in d.glob("*.md") if INK_NOTE.search(f.stem)]
        nested = [f for f in sub.glob("*.md") if INK_NOTE.search(f.stem)] if sub.is_dir() else []
        if len(flat) + len(nested) > 1 and flat:
            ensure_dir(sub)
            for f in flat:
                if not (sub / f.name).exists():
                    f.rename(sub / f.name)
                    moved[f] = sub / f.name
            log(f"Ink: {d.relative_to(VAULT)}: {len(flat) + len(nested)} ink notes, kept together in {INK_SUB}/")
        elif len(nested) == 1 and not flat:
            f = nested[0]
            f.rename(d / f.name)
            moved[f] = d / f.name
            if not any(sub.iterdir()):
                sub.rmdir()
            log(f"Ink: {d.relative_to(VAULT)}: one ink note left, moved out of {INK_SUB}/")
    if moved:
        rel = {a.relative_to(VAULT).as_posix(): b.relative_to(VAULT).as_posix() for a, b in moved.items()}
        for entry in ink.values():
            entry["files"] = [rel.get(f, f) for f in entry.get("files", [])]
        save_state(state)


def move_into_folder(rel, note_dir, sent):
    """Move the original note into its note folder (once), keeping its send record.
    Returns its vault path after the move."""
    if not rel:
        return rel
    src = VAULT / rel
    dest = note_dir / src.name
    if src.parent == note_dir or not src.exists():
        return rel
    if dest.exists():
        log(f"Ink: {rel}: not moved, {dest.relative_to(VAULT)} already exists")
        return rel
    src.rename(dest)                           # rename keeps the file's time and content
    new = dest.relative_to(VAULT).as_posix()
    sent[new] = sent.pop(rel)
    log(f"Ink: moved {rel} into {note_dir.relative_to(VAULT)}/ with its ink note")
    return new


def ink_back(state):
    ink = state.setdefault("ink", {})
    sent = state.get("sent", {})
    editing = {k.get("path") for k in sent.values() if k.get("mode") == "notebook"}
    for path, node in sorted(REMARKABLE["docs"].items()):
        if not path.startswith(SEND_ROOT + "/") or not node.get("id"):
            continue
        if path in editing:
            continue  # a note switched to a notebook: its text is handled by edit_switch()
        stamp = f"{node.get('version')}|{node.get('modifiedClient')}"
        known = ink.get(path)
        if (known and known["stamp"] == stamp and known.get("v") == INK_VERSION
                and all((VAULT / f).exists() for f in known["files"])):
            continue
        try:
            files = import_ink(path, node, sent)
            ink[path] = {"stamp": stamp, "files": files, "v": INK_VERSION}
            if files:
                log(f"Ink: {path}: {len(files) - 1} page(s) with writing")
        except Exception as e:
            log(f"Ink: {path}: ERROR {e}")
        save_state(state)


def run_once(state):
    folders, notebooks = list_remarkable()
    # A reMarkable that lists nothing at all, while documents are known to have been on it, is
    # treated as a fault (logged out, cloud not ready): nothing is judged "deleted" from it.
    REMARKABLE["empty"] = not REMARKABLE["docs"]
    read_settings()
    handle_requests(state)
    ticked = sync_settings(state, folders)
    if SETTINGS["values"]["paused"]:
        # Paused from the plugin: nothing is sent, imported or switched. The folder lists
        # and the status file are still kept up to date, so the plugin's screen stays right.
        ticked_folders("send", SEND_HEADING, state.setdefault("send_folders", {}), vault_folders())
        retire_settings_note()
        write_status(state, folders)
        save_state(state)
        return
    renudge()
    try:
        send_notes(state)
    except Exception as e:
        log(f"Send: ERROR {e}")
    try:
        edit_switch(state)
    except Exception as e:
        log(f"Edit: ERROR {e}")
    try:
        if SETTINGS["values"]["ink"]["bringBack"]:
            ink_back(state)
            tidy_ink(state)
    except Exception as e:
        log(f"Ink: ERROR {e}")
    # Imported notebooks whose folder was switched off, or that were deleted on the reMarkable.
    listed = {nb["id"]: nb for nb in notebooks}
    for nid, known in list(state["notebooks"].items()):
        if not known.get("dir"):
            continue
        nb = listed.get(nid)
        if nb is None:
            # Only notebooks seen in a chosen folder since this rule exists ("on"): notes kept
            # from notebooks deleted long ago are left alone.
            if known.get("on") and not REMARKABLE.get("empty") and not remarkable_has(nid):
                def gone(nid=nid, rel=known["dir"]):
                    state["notebooks"].pop(nid, None)
                    return remove_vault_path(state, rel)
                plan_removal(f"nb:{nid}", f"{known['dir']} in the vault (its notebook was deleted on the reMarkable)", gone)
        elif nb["folder"] in ticked:
            known["on"] = True
            known["name"] = f"{nb['folder'] or TOP_LEVEL}/{nb['name']}"
        elif known.get("on"):
            # Its folder was switched off: done at once. (Notebooks imported before this rule
            # existed carry no "on" mark and are left alone.)
            try:
                log(f"{known['dir']}: its folder is no longer imported; the notes: {remove_vault_path(state, known['dir'])}")
                del state["notebooks"][nid]
            except Exception as e:
                log(f"{known['dir']}: ERROR {e}")
    for nb in notebooks:
        if nb["folder"] not in ticked:
            continue
        known = state["notebooks"].get(nb["id"], {})
        if known.get("dropped"):
            continue  # its notes were deleted in the vault and the notebook is kept unsynced
        if known.get("dir") and known.get("on") and not (VAULT / known["dir"]).exists():
            # The notes made from this notebook were deleted in the vault.
            mode = SETTINGS["values"]["deletions"]["copyDeleted"]
            label = f"{nb['folder'] or TOP_LEVEL}/{nb['name']}"
            if mode == "keep":
                def drop(known=known):
                    known["dropped"] = True
                    return "the notebook is kept and no longer imported"
                plan_removal(f"drop:{nb['id']}", f"{label} (its notes were deleted in the vault)", drop)
                continue
            if mode == "delete":
                def gone(nb=nb):
                    state["notebooks"].pop(nb["id"], None)
                    path = f"{nb['folder']}/{nb['name']}" if nb["folder"] else nb["name"]
                    return remove_remarkable_doc(state, path, keep_ink=False)
                plan_removal(f"tab:{nb['id']}", f"{label} on the reMarkable (its notes were deleted in the vault)", gone)
                continue
        if writeback_on(nb) and known.get("pages") and known.get("layout") == LAYOUT:
            try:
                if check_writeback(nb, known) == "waiting":
                    save_state(state)
                    continue
            except Exception as e:
                log(f"{nb['folder'] or TOP_LEVEL}/{nb['name']}: write-back ERROR {e}")
            save_state(state)
        if known.get("stamp") == nb["stamp"] and (
                known.get("kind") == "other"
                or (known.get("dir") and known.get("files")
                    and all((VAULT / f).exists() for f in known["files"]))):
            images = SETTINGS["values"]["notebooks"]["pageImages"]
            if not old_layout(known) and (known.get("kind") == "other" or known.get("images", True) == images):
                continue  # unchanged, and nothing of it was deleted in Obsidian
        try:
            result = import_notebook(nb, state, folders)
            if state["notebooks"].get(nb["id"], {}).get("dir"):
                state["notebooks"][nb["id"]].update(on=True, name=f"{nb['folder'] or TOP_LEVEL}/{nb['name']}")
            renudge()
            log(f"{nb['folder'] or TOP_LEVEL}/{nb['name']}: {result}")
        except Exception as e:  # one bad notebook must not stop the others
            log(f"{nb['folder'] or TOP_LEVEL}/{nb['name']}: ERROR {e}")
        save_state(state)
    settle_conflicts(state)
    settle_removals(state)
    tidy_trash(state)
    tidy_remarkable_folders()
    save_state(state)
    retire_settings_note()
    write_status(state, folders)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if not VAULT.is_dir():
        sys.exit(f"Vault folder {VAULT} is missing")
    log(f"rMObsidian Server started: every {INTERVAL}s, vault {VAULT}, settings from {SETTINGS_FILE} or {SETTINGS_NOTE}")
    log(f"Write-back: {', '.join(WRITEBACK_FOLDERS) if WRITEBACK_FOLDERS else 'off'} (settle {WRITEBACK_SETTLE:.0f}s)")
    setup()
    state = load_state()
    LIVE["state"] = state
    start_api()
    while running:
        try:
            with LOCK:
                run_once(state)
            kuma_push()
        except Exception as e:
            log(f"Run failed: {e}")
            try:
                status_failed()
            except OSError:
                pass
        # Between checks, look every 2 seconds for page notes you edited in a write-back
        # folder, and start the next run as soon as one has been still for WRITEBACK_SETTLE.
        started = time.time()
        for second in range(INTERVAL):
            if not running:
                break
            time.sleep(1)
            if WRITEBACK_FOLDERS and second % 2 == 1 and edit_ready(state, started):
                break


if __name__ == "__main__":
    main()
