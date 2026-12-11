# CLAUDE.md: instructions for working in rMObsidian

rMObsidian connects a reMarkable to an Obsidian vault through a server the owner runs (AGPL-3.0). Three
parts: the server (a Docker image, Python), the reMarkable part (one `.qmd` file for the reMarkable's interface) and the
plugin (TypeScript, Obsidian). Read this page first, then [CONTRIBUTING.md](CONTRIBUTING.md) (how to build, test,
change and release) and [STANDARDS.md](STANDARDS.md) (the rules in full).

## The check

One command proves a change, and it is the proof while the repository is private and no workflow runs:

```text
bash scripts/check.sh
bash scripts/check.sh --image      (also builds the image and runs the tests inside it)
```

It runs the repository checks and the lint tools, the server's tests, and the plugin's lint and build, prints one
`CHECK` line and exits 0 only when no step failed and none is incomplete. Run it before every commit that is handed
over, every push and every pull request. It never installs a tool and never downloads a dependency.

## Where things are

| Path | Holds |
|---|---|
| `server/` | the server: `rmobsidian_server.py` and its modules, `tests/` with the pretend reMarkable |
| `remarkable/` | `rmobsidian-<software>.qmd`, the entry under More, and the example of its settings file |
| `plugin/` | the Obsidian plugin's sources; `main.js` is built and never tracked |
| `deploy/` | examples of what a user copies to run the server |
| `docs/` | `INSTALL.md`, `BUILDING.md`, branding, screenshots |
| `scripts/` | the check, the version and the release-notes scripts |

## Rules for a change

- Work on `feature/<slug>`, `fix/<slug>`, `chore/<slug>` or `release/x.y.z`; `main` is the only long-lived branch. A
  branch is squash-merged and deleted on both sides at merge.
- A commit has one imperative subject line of at most 72 characters and an optional body with what and why; no
  quotations, attributions, absolute paths or session names. Commits carry the no-reply identity that
  `scripts/bump_version.py` states.
- A change to what the server does with a note or a page has a test in `server/tests/`. A change to what a user
  sees, or to what is removed, runs on a device before it is merged; a test against the pretend reMarkable does not
  prove what a reMarkable does.
- When a device behaves differently from the model, make the server log what it sees before changing what it does.
- A new rule says what it does with state written before it existed.
- The server changes only what it made and removes into a trash before it deletes.
- Messages a user reads say "server", never the machine it runs on.
- Versions are written by `scripts/bump_version.py`, never by hand. Documents follow the style of STANDARDS.md:
  the reference voice, no logs or dated notes, no em or en dashes; every command in a document is checked against
  its program's official documentation and linked.
- The frozen identity in CONTRIBUTING.md never changes once a release has shipped.
- A deviation from STANDARDS.md is one sentence in CONTRIBUTING.md under "Deviations from the standard".

## Never

- Never write a host name, address, tailnet name, device id, account name, e-mail address or token of a real
  installation into a tracked file, a commit message, an issue or a log excerpt. Examples use `example.com`, the
  addresses of RFC 5737 and `CHANGE_ME`.
- Never ask for, print or compare a secret in the clear. A token is compared by its length and a short fingerprint.
- Never commit anything of reMarkable's or Obsidian's: a firmware file, a template, a font, an icon, an extracted
  interface file. A patch holds only the lines it adds.
- Never push, tag, publish a release, change the repository's visibility, open a pull request on a private
  repository or enable a workflow without the owner's approval, given for that action. A private repository runs no
  workflow.
- Never install or download a tool or a dependency without the owner's approval, and never silence a warning with a
  global setting.
