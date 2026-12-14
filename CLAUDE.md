# CLAUDE.md: instructions for working in rMObsidian

rMObsidian connects a reMarkable to an Obsidian vault through a server the owner runs (AGPL-3.0). The server is
rmfakecloud-rs (its own repository, Rust), which does the syncing itself. This repository holds the two parts that
run elsewhere: the reMarkable part (one `.qmd` file for the reMarkable's interface) and the plugin (TypeScript,
Obsidian). Read this page first, then [CONTRIBUTING.md](CONTRIBUTING.md) (how to build, test,
change and release) and [STANDARDS.md](STANDARDS.md) (the rules in full).

## The check

One command proves a change locally, before CI runs the same checks on the pull request:

```text
bash scripts/check.sh
```

It runs the repository checks, the check of the reMarkable file and the lint tools, and the plugin's lint and build, prints one
`CHECK` line and exits 0 only when no step failed and none is incomplete. Run it before every commit that is handed
over, every push and every pull request. It never installs a tool and never downloads a dependency.

## Where things are

| Path | Holds |
|---|---|
| `remarkable/` | `rmobsidian-<software>.qmd`, the entries under More, the example of its settings file and its two icons |
| `plugin/` | the Obsidian plugin's sources; `main.js` is built and never tracked |
| `docs/` | `INSTALL.md`, `BUILDING.md`, branding, screenshots |
| `scripts/` | the check, the version and the release-notes scripts |

## Rules for a change

- Work on `feature/<slug>`, `fix/<slug>`, `chore/<slug>` or `release/x.y.z`; `main` is the only long-lived branch. A
  branch is squash-merged and deleted on both sides at merge.
- A commit has one imperative subject line of at most 72 characters and an optional body with what and why; no
  quotations, attributions, absolute paths or session names. Commits carry the no-reply identity that
  `scripts/bump_version.py` states.
- A change to what happens to a note or a page belongs in rmfakecloud-rs, with a test there. A change here to what a
  user sees runs on a device before it is merged: the check proves the files are well formed, not what a reMarkable
  or Obsidian does with them.
- The `.qmd` file follows what `scripts/check_qmd.py` enforces: no `//` outside a quoted string in code, braces
  around every handler that is a statement, and menu icons of our own read from
  `file:///home/root/.config/rmobsidian/archive-*.svg`.
- The reMarkable part keeps working with the server as it is installed: a request the server does not know yet has
  a fallback, and an answer field it does not send yet is optional.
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
- Never push a tag, publish a release, change the repository's visibility or change a workflow's triggers
  without the owner's approval, given for that action. A change reaches `main` only through a pull request.
- Never install or download a tool or a dependency without the owner's approval, and never silence a warning with a
  global setting.
