# Contributing to rmObsidian

How to build, test, change and release. [STANDARDS.md](STANDARDS.md) is the reference for every rule named here;
[CLAUDE.md](CLAUDE.md) is the short form for a session.

## The one rule

What a user sees or loses is never changed without a run on a device. The check proves that the files are well
formed; only a reMarkable proves what the reMarkable does, and only Obsidian what the plugin does.

## The parts

The server is [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs): it syncs the vault and the reMarkable
itself, and its own repository holds its code and tests. This repository holds the reMarkable part and the plugin.
A change to what happens to a note or a page is a change there.

## Build

Node 22 for the plugin; the reMarkable part is not built. The commands are in [docs/BUILDING.md](docs/BUILDING.md).

## Tests

`scripts/check_qmd.py` reads `remarkable/rmobsidian-3.29.qmd` the way xovi's loader (qmldiff) reads it and fails on
what would make the reMarkable drop the file: a `//` outside a quoted string in code, and a handler that is a
statement without braces. With Qt's `qmlformat` installed, the inserted QML is parsed too.

The plugin's tests are `plugin/src/*.test.ts`, run by Node's own test runner with `npm test` in `plugin/`: they cover
the names of the vault's two files. Its lint rules and type check run in the local check, and a change to it is run
in Obsidian. A change to the reMarkable file is run on a reMarkable.

## The local check

```sh
bash scripts/check.sh
```

It prints one `CHECK` line and exits 0 only when no step failed and none is incomplete. The Lint and CI workflows run
the same steps on a pull request. It installs nothing: markdownlint-cli2 0.24.1, yamllint
1.38.0, actionlint 1.7.12 and shellcheck are installed by hand once, and the plugin's build tools with `npm ci` in
`plugin/`.

## Changing the code

1. Branch `fix/<slug>`, `feature/<slug>` or `chore/<slug>` from main.
2. Make the change.
3. `bash scripts/check.sh` passes.
4. A change to what a user sees or to what is removed runs on a device: say in the pull request which reMarkable
   software and what was done.
5. Squash merge; add the CHANGELOG line under `## Unreleased`.

## Security fixes

A fix for a reported weakness follows the project's
[security fix flow](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/CONTRIBUTING.md#security-fixes):
a draft advisory, neutral branch and pull request titles, the release, then the advisory. Never describe an unfixed
weakness in a public issue, pull request, commit message or CHANGELOG entry.

## Making a release

The flow is in STANDARDS.md under "Release flow"; `.github/RELEASE_CHECKLIST.md` is the list to tick, opened as an
issue: `gh issue create --title "Release x.y.z checklist" --body-file .github/RELEASE_CHECKLIST.md`. In short: the
local check, a run of both parts on a device, `python scripts/bump_version.py x.y.z`, push main, and on approval
`bump_version.py x.y.z --tag` and the push of the tag.

## Repository layout

| Path | Holds |
|---|---|
| `remarkable/` | `rmobsidian-3.29.qmd`, the entries under More; `config.example.qml` |
| `plugin/` | the Obsidian plugin: `src/main.ts` (the plugin and its settings screen), `model.ts` (the settings and status files), `spelling.ts` (those files whatever the case of their names), `folders.ts`, `lists.ts`, `compare.ts` (its windows), `numbers.ts` and `reading.ts` (list numbers as the reMarkable counts them), `styles.css` (the plugin's screens, and how notebooks from the reMarkable look in the vault) |
| `docs/`, `scripts/`, `.github/` | as STANDARDS.md describes |

## How the parts talk

The plugin makes no network connection. It writes `reMarkable/rmObsidian settings.json` in the vault and reads
`reMarkable/rmObsidian status.json`, which the server writes; the vault's own sync carries both. A request from the
plugin (approve removals, switch a note, archive, empty the trash) is an entry in the settings file's `requests`
list, which the server answers in the status file. The reMarkable part calls the server's API with the token:
`POST <url>/api/switch` with `{"id", "to"}`, where `to` is `notebook` or `pdf` (`toggle` when the document's type
cannot be read). `<url>` is the server's address followed by `/obsidian`. **Archive to server** is the server's own
patch and is not in this repository. Before it asks for a switch it tells the reMarkable to sync (the list's own retry for that document,
and the sync check), and after an answer that agrees it starts the sync check again. A refusal is answered with 422
and its reason, which the entry shows. A switch the server holds until the sync is answered with a `request`; the
menu then asks `GET <url>/api/switch/<request>` once a second while the answer's `state` is `held`, and shows the
`message` of a `failed` one. The **Send to vault** entries make no request of their own: they put the
document into the reMarkable's mail queue as a PDF or as PNG images for the address `vaultAddress`, and the
reMarkable posts the mail to the server as it does for **Send by email**.

## Versions

One version for both parts, written by `scripts/bump_version.py` into `plugin/manifest.json`, `plugin/package.json`
and `plugin/package-lock.json`. The tag is the bare version.

## Frozen identity

| Item | Value |
|---|---|
| Plugin id | `rmobsidian` |
| Files in the vault | `reMarkable/rmObsidian settings.json`, `reMarkable/rmObsidian status.json`, the folder `reMarkable/`, `reMarkable/Trash/` |
| Folders on the reMarkable | `Obsidian/`, `Obsidian/Archive/` |
| API the reMarkable part calls | `GET /api/health`, `POST /api/switch`, `GET /api/switch/<request>`, `POST /api/archive` below the address in `config.qml`, with a bearer token |
| reMarkable settings file | `/home/root/.config/rmobsidian/config.qml` with `url` and `token`, and optionally `vaultAddress` |

The image `ghcr.io/maymipr/rmobsidian`, its state folder and its settings belonged to the rmObsidian Server, which is
retired; rmfakecloud-rs reads that server's `state.json` once, as its Obsidian guide describes.

## Deviations from the standard

- There is no server part, so no `server/` and `deploy/` folders, no image and no server tests: rmfakecloud-rs does
  the server's work, and the Python server this repository held is retired.
- The plugin's lint configuration switches off two rules of its host's rule set, each with its reason in
  `plugin/eslint.config.mjs`: the manifest rule that forbids the host's name in a plugin's name (the project's name
  holds it), and the advice to use the declarative settings API (it needs a newer app than the plugin supports).
- The plugin (`plugin/`) is TypeScript, because Obsidian loads plugins as JavaScript.
- The tablet menu (`remarkable/*.qmd`) is a qmldiff file, because qmldiff patches the tablet's QML with it.
- The scripts (`scripts/*.py`) are Python, so this repository needs no Rust toolchain.
