# Standards

The rules every repository of this kind follows: layout, naming, branches, versions, commits, documents, hygiene,
the CI and release standard and the development flows. A repository of this kind connects a reMarkable to
another app through a server the owner runs: a server part, a reMarkable part and, where the other app takes one, a
plugin. CONTRIBUTING.md is the short form for a change; this page is the reference, the same text in every such
repository, and is never edited in one. A deviation is one sentence in CONTRIBUTING.md under "Deviations from the
standard", with its reason, and is recorded nowhere else.

## Tree

| Path | Holds |
|---|---|
| `server/` | the server part: `Dockerfile`, `<id>_server.py` and its modules, `tools/` (scripts that run inside the container by hand), `tests/` (the `unittest` cases and the pretend reMarkable they run against), and small programs built into the image in a folder each |
| `remarkable/` | the reMarkable part. A patch for the reMarkable's own interface is one file named with the software version it is written for (`<id>-<software>.qmd`); an app is a folder per app with its sources and `build.sh`; `config.example.qml` shows the settings a user fills in |
| `plugin/` | the plugin part, when the other app takes one: its sources, `manifest.json`, the build and lint configuration. The built file is never tracked |
| `deploy/` | what a user copies to run the server: `compose.example.yml`, `env.example`, example configuration of the services it needs |
| `docs/` | `INSTALL.md` (the full install, every part), `BUILDING.md` (building each part from source), `branding/` (banners, icon, social preview, `colours.json`), `screenshots/` |
| `scripts/` | `bump_version.py`, `release_notes.py`, `check_repo.py`, `check.sh` |
| `.github/` | the three workflows, the issue forms, the pull request template, `RELEASE_CHECKLIST.md`, CODEOWNERS |

Root files: `README.md` (purpose, contents, quick start, links), `LICENSE` (AGPL-3.0), `CONTRIBUTING.md`,
`CLAUDE.md` (the short instructions for a session), `CHANGELOG.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`,
`STANDARDS.md`, `.provenance`, `.editorconfig`, `.gitattributes`, `.gitignore`, `.markdownlint-cli2.yaml`,
`.yamllint.yaml`. A folder for files that go into the other app as they are (a CSS snippet, a template) is named
after that app.

## Naming

| Item | Rule | Example |
|---|---|---|
| Project | the repository's name: `rM` and the other app's name; the id is the name in lower case | rMExample, `rmexample` |
| Parts | the project's name and the part: Server, reMarkable, Plugin. A label in documents; a part keeps the project's bare name where its host shows a name (an app launcher, a plugin list) | rMExample Server |
| Server program | `server/<id>_server.py`; modules beside it named by their job | `rmexample_server.py` |
| Image | `ghcr.io/<owner>/<id>` in lower case, tagged with the version and `latest` | `ghcr.io/owner/rmexample:1.2.0` |
| Container, service user | the id | `rmexample` |
| Settings of the server | environment variables in upper snake case; a secret's name is prefixed with the id in upper case | `INTERVAL_SECONDS`, `RMEXAMPLE_API_TOKEN` |
| reMarkable patch | `<id>-<software>.qmd`, the software version shortened to its first two numbers | `rmexample-3.29.qmd` |
| Release files | the plugin's files under the names its host requires; every other file `<id>-<version>-<part>.<ext>`, a reMarkable patch as it is named in the tree | `rmexample-1.2.0-remarkable.zip` |
| Tests | `server/tests/test_<area>.py`, standard library `unittest` | `test_page_notes.py` |
| Documents | upper case in the root and directly under `docs/`; lower-kebab below that | `docs/INSTALL.md` |
| Branding | `docs/branding/<id>-` banner dark and light (SVG), icon (SVG and 512 px PNG), social (SVG and PNG), and the reMarkable icon where an app has one | `rmexample-banner-light.svg` |
| Screenshots | `docs/screenshots/hero.png`; `<part>.png` and `<part>-<view>.png` in lower case | `plugin-conflict.png` |

A name the user sees says what the thing does in the user's words. Messages of an app say "server", never the
machine it runs on. The names of reMarkable, of the other app and of their products are their owners' and are used
only to say what the project connects to.

The frozen identity never changes once a release has shipped: the image name, the names of the settings and of the
files the server keeps in its state folder and in the vault or the other app, the plugin id, the app id on the
reMarkable, and the paths and JSON keys of the server's API. A change to one of them is a migration the server performs
itself, stated in the CHANGELOG. CONTRIBUTING.md records the values under "Frozen identity".

## Branches

`main` is the only long-lived branch, on GitHub and locally. Work happens on `feature/<slug>`, `fix/<slug>`,
`chore/<slug>` or `release/x.y.z`; a branch is squash-merged by pull request and deleted on both sides at merge.
Release tags are created only on approval, recorded with its date.

## Versions

One version for the repository, the same in every part. `0.x` until the first public release, then `1.0.0`; a new
feature raises the middle number, a fix the last. `scripts/bump_version.py` writes every version; a version is never
edited by hand, and `scripts/check_repo.py` fails when the parts disagree. A tag is the bare version (`1.2.0`,
`1.2.0-rc.1`) without a leading `v`: a plugin's host and its beta installer read the version from the tag, and the
repositories without a plugin use the same form.

## Commits

One imperative subject line of at most 72 characters; an optional body stating what and why. No quotations, no
attributions, no absolute paths, no session names. The no-reply account on every commit.

## Documents

1. Official reference voice: present tense, imperative or declarative, impersonal.
2. Each document states its purpose, scope and what a reader needs, and nothing else.
3. No logs, diaries, session notes, progress updates, dated entries, narrative of work done, brainstorms or
   conversation history. A date appears only as part of a fact a reader needs (a release date, a pin's date).
4. One authoritative place per fact; other documents link to it.
5. Short sections, tables and numbered steps for procedures. An install step names the machine it runs on, says what
   each command does and why, and ends with a check the reader can see.
6. No filler, hedging, repeated explanation, outdated sections or commented-out instructions.
7. No absolute paths of a person's machine, no old names, no quotations of or attributions to a person. A decision is
   stated as the rule it produced, with the date of its approval where the date matters.
8. Behaviour-driving files (checklists, templates, workflows, policy files) keep every rule, constraint and
   instruction when reworded; required front matter and schemas stay valid.
9. A command in a document is checked against the official documentation of the program it runs, and the document
   links that page.

## Hygiene

LF line endings everywhere; four-space indentation, two in YAML, tabs in the plugin (its host's sample) and in Go;
actions pinned by commit SHA; no em or en dashes.

Nothing private is tracked: no host name, address, tailnet name, device id, account name, e-mail address or token of
a real installation. Examples use `example.com`, the documentation addresses of RFC 5737 and `CHANGE_ME`. Secrets
live in files the `.gitignore` names (`.env`, `rmapi.conf`, `config.qml`), and each has a tracked example beside it.

Nothing of reMarkable, of the other app or of a third party ships unless its licence allows it and `.provenance`
names the file, its origin and its licence: no firmware file, font, icon, template or extracted interface file. A
patch for the reMarkable's interface holds only the lines it adds or changes.

The server changes only what it made, on the reMarkable and in the other app, and removes into a trash before it
deletes. A rule that removes something is stated in the user's documentation before it ships.

## Compatibility

A reMarkable part is written for one software version of the reMarkable and says so in its file name and in the README's
compatibility table, which lists every combination that has been run on a device, with the device. A combination that
has not been run is not listed. Support for a new software version is a new file beside the old one; the old one
leaves the tree when its version can no longer be installed.

## Dependencies

The image is built on the newest base image and the newest sources of the programs it builds (the owner's rule: a
build always takes the latest). A release image is therefore the snapshot of its build day: the release publishes
`VERSIONS.txt`, the versions and commits that image holds. The plugin's build tools are pinned by its lock file, and
its host's libraries are pinned to the versions the host's package asks for.

## CI and release standard

### Workflows

| Workflow | Trigger | Does |
|---|---|---|
| Lint (`lint.yml`) | push to main, pull request, by hand | Markdown, YAML, actionlint with shellcheck, the shell scripts, `scripts/check_repo.py`; one Ubuntu job |
| CI (`ci.yml`) | push to main and pull request (documents and `docs/` ignored), by hand | builds the image and runs the server's tests inside it; lints and builds the plugin; builds the reMarkable app; zero warnings |
| Build and release (`release.yml`) | a version tag; by hand, with a version to publish it or without for artifacts only | the tag checked against every version; the image for amd64 and arm64, the plugin, the reMarkable part; on a pushed tag only: the image pushed, checksums, attestations, notes, the GitHub release |

### Rules

1. The header comment of every workflow states purpose, trigger, runners and what the workflow does not do, in the
   documentation style above.
2. GitHub-owned actions only, pinned by commit SHA with the version in a comment. A tool no GitHub-owned action
   provides is called from a `run` step by its command line.
3. `permissions: contents: read` at the top; `contents: write` only on the job that publishes a release, which also
   holds `id-token` and `attestations` for the build provenance attestations; `packages: write` only on the jobs that
   push the image; no other job has a write permission; `persist-credentials: false` on every checkout.
4. `workflow_dispatch` on every workflow; one concurrency group per workflow and ref; Lint and CI cancel the
   superseded run, Build and release never cancels and publishes only a version that every part holds, from a pushed tag or from a run
   by hand that names it (the release then creates the tag). Every job states a time limit (`timeout-minutes`).
5. Every file a workflow downloads is checked against its SHA-256 before it is used, and a tool it installs is named
   with its exact version.
6. No secret value is echoed. The workflows use the run's own token and no other secret.
7. A private repository runs no workflow: its push- and tag-triggered workflows stay disabled, no pull request is
   opened to trigger one and no tag is pushed, and `scripts/check.sh` proves the same steps locally. Every step reads
   `ok`, `skipped`, `incomplete` or `fail` in the one CHECK line; a step that did not run is never `ok`. The script
   never installs a tool: a missing one makes its step `incomplete`. The workflows are enabled when the repository
   becomes public.
8. A workflow whose trigger can never fire in its repository is deleted, not disabled.
9. A workflow beyond the three is a deviation, recorded in CONTRIBUTING.md (never here) with its trigger and purpose.
10. Zero warnings. A run passes only when every job reports no compiler, lint, actionlint or workflow annotation
    warning. A false positive is silenced at its line with a comment naming the cause, never by a global setting.

### Pins

| Item | Pin |
|---|---|
| Runners | `ubuntu-24.04`; `ubuntu-24.04-arm` for the arm64 image |
| Node for the plugin | 22 |
| Python for the lint job | 3.12 |
| markdownlint-cli2 | 0.24.1 |
| yamllint | 1.38.0 |
| actionlint | 1.7.12 |

### Release flow

1. `CHANGELOG.md` holds the version's entries under `## Unreleased` (New, Improved, Fixed, Known issues).
2. The release checklist is opened as an issue from `.github/RELEASE_CHECKLIST.md`.
3. `scripts/check.sh` passes with zero warnings; on a public repository Lint and CI are green on main.
4. The release has run on a device: every part installed from the files of this version, by the steps of
   `docs/INSTALL.md`, on the reMarkable software the compatibility table names.
5. `python scripts/bump_version.py x.y.z` writes the version into every part, dates the CHANGELOG section and
   commits. Push main.
6. On approval, `bump_version.py x.y.z --tag` and push the tag, or run Build and release by hand with the version.
   Build and release publishes the image, the files of
   every other part, `SHA256SUMS.txt`, `VERSIONS.txt`, the attestations and the notes; a `-rc.N` tag publishes a
   pre-release and leaves the image's `latest` where it is.
7. A release that fails after the tag is fixed on main and shipped as the next patch version. A tag, a release or an
   image is deleted only on approval, and never once it has been downloaded.

## Development flows

A change:

1. Branch `fix/<slug>`, `feature/<slug>` or `chore/<slug>` from main.
2. Make the change, with a test in `server/tests/` for a change to what the server does with a note or a page.
3. `scripts/check.sh` passes. Open a pull request; Lint and CI run (public) or the local check stands in (private).
4. A change to what a user sees or to what is removed runs on a device before it is merged.
5. Squash merge; the branch is deleted on both sides. Add the CHANGELOG line under `## Unreleased`.

A new software version of the reMarkable:

1. Read what changed in the interface files the reMarkable part touches, on a device with that version.
2. Add the new file beside the old one, named with the new version; change nothing in the old one.
3. Run every entry of the reMarkable part on the device. Add the combination to the README's compatibility table.
