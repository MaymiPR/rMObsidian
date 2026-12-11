"""A pretend reMarkable for the server's tests: documents live in a dict, and rmapi and rmpatch are replaced, so the
server's own code runs unchanged against it. No network, no reMarkable, no cloud."""
import io
import json
import os
import shutil
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

_SCRATCH = Path(tempfile.mkdtemp(prefix="rmobsidian-tests-"))
os.environ.update(VAULT_DIR=str(_SCRATCH / "vault"), STATE_FILE=str(_SCRATCH / "state" / "state.json"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rmobsidian_server as svc  # noqa: E402

svc.setup()
LOG = []
svc.log = LOG.append
_REAL_RUN = svc.subprocess.run


class Remarkable:
    """The cloud's documents, and the stand-ins for the two programs that reach them."""

    def __init__(self):
        self.docs = {}      # path -> {"id", "files": {name: bytes}, "version"}
        self.author = str(uuid.uuid4())

    def by_id(self, doc_id):
        return next((p, d) for p, d in self.docs.items() if d["id"] == doc_id)

    def relist(self):
        svc.REMARKABLE["docs"] = {p: {"id": d["id"], "version": d["version"], "modifiedClient": "x", "name": p.rsplit("/", 1)[-1]}
                              for p, d in self.docs.items()}

    def rmapi(self, args, cwd=None, timeout=300):
        if args[0] == "get":
            path, doc = self.by_id(args[2])
            with zipfile.ZipFile(Path(cwd) / (path.rsplit("/", 1)[-1] + ".rmdoc"), "w") as z:
                for name, data in doc["files"].items():
                    z.writestr(name, data)
        elif args[0] == "rm":
            self.docs.pop(args[1].lstrip("/"))
        elif args[0] == "mv":
            self.docs[args[2].lstrip("/")] = self.docs.pop(args[1].lstrip("/"))
        elif args[0] == "put":
            src, dest = Path(args[-2]), args[-1].strip("/")
            if src.suffix == ".rmdoc":
                with zipfile.ZipFile(src) as z:
                    files = {n: z.read(n) for n in z.namelist()}
                doc_id = next(n for n in files if n.endswith(".content"))[:-8]
            else:
                doc_id = str(uuid.uuid4())
                files = {f"{doc_id}.content": json.dumps({"fileType": "pdf", "tags": [], "pageTags": [], "pages": ["p1"]}).encode(),
                         f"{doc_id}.pdf": src.read_bytes()}
            self.docs[f"{dest}/{src.stem}"] = {"id": doc_id, "files": files, "version": 1}
        elif args[0] != "mkdir":
            raise RuntimeError("fake rmapi: " + " ".join(args))
        return ""

    def run(self, cmd, **kw):
        if cmd[0] != "rmpatch":
            return _REAL_RUN(cmd, **kw)
        _, doc = self.by_id(cmd[1])
        for entry in cmd[2:]:
            name, src = entry.split("=", 1)
            doc["files"][name] = Path(src).read_bytes()
        doc["version"] += 1
        return type("Result", (), {"returncode": 0, "stderr": "", "stdout": ""})()

    # ---- what a person does on the reMarkable
    def add_notebook(self, path, text):
        doc_id, page = str(uuid.uuid4()), str(uuid.uuid4())
        self.docs[path] = {"id": doc_id, "version": 1, "files": {
            f"{doc_id}.content": json.dumps({"fileType": "notebook", "pages": [page]}).encode(),
            f"{doc_id}/{page}.rm": svc.page_with_text(text, self.author)}}
        return doc_id, page

    def _page_key(self, path):
        doc = self.docs[path]
        content = json.loads(next(v for n, v in doc["files"].items() if n.endswith(".content")))
        return f"{doc['id']}/{svc.page_order(content)[0][0]}.rm"

    def text(self, path):
        return svc.page_text(self.docs[path]["files"][self._page_key(path)])[0]

    def types(self, path, edit):
        """Type into the page as the cloud has it: ids are kept and the new text takes the next counters, which
        is also what the reMarkable's own merge leaves behind."""
        doc, key = self.docs[path], self._page_key(path)
        raw = doc["files"][key]
        text = svc.page_text(raw)[0]
        svc.STYLE_EXTRA.clear()
        svc.STYLE_RAW.clear()
        blocks = list(svc.RM["ss"].read_blocks(io.BytesIO(raw)))
        svc.rm_writeback.apply_text(blocks, edit(text), self.author, svc.STYLE_RAW, svc.RM, text)
        out = io.BytesIO()
        svc.RM["ss"].write_blocks(out, blocks)
        doc["files"][key] = out.getvalue()
        doc["version"] += 1

    def rewrites(self, path, edit):
        """Replace the page with a fresh one holding other text: a page saved over the cloud's."""
        doc, key = self.docs[path], self._page_key(path)
        doc["files"][key] = svc.page_with_text(edit(svc.page_text(doc["files"][key])[0]), str(uuid.uuid4()))
        doc["version"] += 1


def fresh(mode="ask"):
    """An empty vault, an empty reMarkable and default settings. Returns (reMarkable, state)."""
    for name in ("vault", "state"):
        shutil.rmtree(_SCRATCH / name, ignore_errors=True)
    (_SCRATCH / "vault").mkdir(parents=True)
    (_SCRATCH / "state").mkdir()
    svc.VAULT = _SCRATCH / "vault"
    svc.STATE_FILE = _SCRATCH / "state" / "state.json"
    svc.EDIT_DIR = svc.STATE_FILE.parent / "edit"
    svc.SETTINGS["values"] = json.loads(json.dumps(svc.DEFAULT_SETTINGS))
    svc.SETTINGS["values"]["conflicts"]["mode"] = mode
    svc.CONFLICTS.clear()
    svc.PLAN.clear()
    svc.IMAGE_LEAD = svc.WRITEBACK_SETTLE = svc.FORMAT_DELAY = svc.SEND_SETTLE = svc.DIR_PAUSE = 0
    LOG.clear()
    remarkable = Remarkable()
    svc.rmapi = remarkable.rmapi
    svc.subprocess.run = remarkable.run
    svc.list_remarkable = remarkable.relist
    svc.remarkable_dir = lambda path: None
    svc.REMARKABLE.update(dirs={""}, docs={})
    state = {"notebooks": {}, "sent": {}, "send_folders": {}}
    svc.LIVE["state"] = state
    return remarkable, state


def set_mode(mode):
    svc.SETTINGS["values"]["conflicts"]["mode"] = mode
