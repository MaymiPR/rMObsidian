# Contributing to rMObsidian

How to build, test, change and release. [STANDARDS.md](STANDARDS.md) is the reference for every rule named here;
[CLAUDE.md](CLAUDE.md) is the short form for a session.

## The one rule

The server changes only what it made, and what a user sees or loses is never changed without a run on a device.
A test against the pretend reMarkable proves the logic; only a reMarkable proves what the reMarkable does.

## Build

Docker for the server, Node 22 for the plugin. The commands are in [docs/BUILDING.md](docs/BUILDING.md).

## Tests

`server/tests/` holds the server's tests, standard library `unittest`. They run against a pretend reMarkable
(`fake_remarkable.py`): documents live in memory, and the two programs that reach the cloud are replaced, so the
server's own code runs unchanged with no network.

| File | Covers |
|---|---|
| `test_merge.py` | joining two edits of one text; list numbers read the way the reMarkable counts them |
| `test_page_notes.py` | a notebook's page notes edited on both sides, under each conflict setting |
| `test_switched_note.py` | a note switched to a notebook: edits each way, and a page the reMarkable merged by itself |

A change to what the server does with a note or a page comes with a test. The plugin has no automated test: its
lint rules and type check run in the local check, and a change to it is run in Obsidian.

## The local check

```sh
bash scripts/check.sh            # every step a tool is present for
bash scripts/check.sh --image    # also the image build and the tests inside it
```

It prints one `CHECK` line and exits 0 only when no step failed and none is incomplete. It is the proof of a change
while the repository is private and no workflow runs. It installs nothing: markdownlint-cli2 0.24.1, yamllint
1.38.0, actionlint 1.7.12 and shellcheck are installed by hand once.

## Changing the code

1. Branch `fix/<slug>`, `feature/<slug>` or `chore/<slug>` from main.
2. Make the change, with its test.
3. `bash scripts/check.sh` passes.
4. A change to what a user sees or to what is removed runs on a device: say in the pull request which reMarkable
   software and what was done.
5. Squash merge; add the CHANGELOG line under `## Unreleased`.

## Making a release

The flow is in STANDARDS.md under "Release flow"; `.github/RELEASE_CHECKLIST.md` is the list to tick, opened as an
issue: `gh issue create --title "Release x.y.z checklist" --body-file .github/RELEASE_CHECKLIST.md`. In short: the
local check, a run of every part on a device, `python scripts/bump_version.py x.y.z`, push main, and on approval
`bump_version.py x.y.z --tag` and the push of the tag.

## Repository layout

| Path | Holds |
|---|---|
| `server/` | `rmobsidian_server.py` (the loop, the API, every rule), `rm_text.py`, `rm_convert.py` and `rm_writeback.py` (the reMarkable's typed text, read and written), `rm_ink.py` and `rm_templates.py` (page images), `md_pdf.py` (notes to PDF), `rmpatch/` (replaces files inside a document in the cloud), `tools/`, `tests/` |
| `remarkable/` | `rmobsidian-3.29.qmd`, the entry under More; `config.example.qml` |
| `plugin/` | the Obsidian plugin: `src/main.ts` (the plugin and its settings screen), `model.ts` (the settings and status files), `folders.ts`, `lists.ts`, `compare.ts` (its windows), `numbers.ts` and `reading.ts` (list numbers as the reMarkable counts them), `styles.css` (the plugin's screens, and how notebooks from the reMarkable look in the vault) |
| `deploy/` | the compose file, the env file and the bridge's configuration, as examples |
| `docs/`, `scripts/`, `.github/` | as STANDARDS.md describes |

## How the parts talk

The plugin makes no network connection. It writes `reMarkable/rMObsidian settings.json` in the vault and reads
`reMarkable/rMObsidian status.json`, which the server writes; the vault's own sync carries both. A request from the
plugin (approve removals, switch a note, empty the trash) is an entry in the settings file's `requests` list, which
the server answers in the status file. The reMarkable part calls the server's API with the token.

## Versions

One version for the three parts, written by `scripts/bump_version.py` into `server/rmobsidian_server.py`,
`plugin/manifest.json`, `plugin/package.json` and `plugin/package-lock.json`. The tag is the bare version.

## Frozen identity

| Item | Value |
|---|---|
| Image | `ghcr.io/maymipr/rmobsidian` |
| Plugin id | `rmobsidian` |
| Files in the vault | `reMarkable/rMObsidian settings.json`, `reMarkable/rMObsidian status.json`, the folder `reMarkable/`, `reMarkable/Trash/` |
| Folders on the reMarkable | `Obsidian/`, `Obsidian/Archive/` |
| Server state | `/state/state.json`, `/state/edit/` |
| API | `GET /api/health`, `POST /api/switch`, the bearer token `RMOBSIDIAN_API_TOKEN` |
| reMarkable settings file | `/home/root/.config/rmobsidian/config.qml` with `url` and `token` |
| Service user | 1993 |

## Deviations from the standard

- The plugin's lint configuration switches off two rules of its host's rule set, each with its reason in
  `plugin/eslint.config.mjs`: the manifest rule that forbids the host's name in a plugin's name (the project's name
  holds it), and the advice to use the declarative settings API (it needs a newer app than the plugin supports).
