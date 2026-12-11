<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/branding/rmobsidian-banner-dark.svg">
    <img src="docs/branding/rmobsidian-banner-light.svg" alt="rMObsidian: your Obsidian notes on reMarkable, and back" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/MaymiPR/rMObsidian/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/MaymiPR/rMObsidian?color=5B45C9&label=release"></a>
  <a href="https://github.com/MaymiPR/rMObsidian/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/MaymiPR/rMObsidian/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Parts: Server, reMarkable, Plugin" src="https://img.shields.io/badge/parts-Server%20%7C%20Remarkable%20%7C%20Plugin-241d4d">
  <img alt="reMarkable software: 3.29" src="https://img.shields.io/badge/reMarkable%20software-3.29-241d4d">
  <img alt="Tested on: Paper Pro Move" src="https://img.shields.io/badge/tested%20on-Paper%20Pro%20Move-241d4d">
  <a href="LICENSE"><img alt="License: AGPL v3" src="https://img.shields.io/badge/license-AGPL--3.0-5B45C9"></a>
  <a href="https://claude.com/claude-code"><img alt="Built with Claude Code" src="https://img.shields.io/badge/built%20with-Claude%20Code-D97757?logo=claude&logoColor=white"></a>
</p>

# rMObsidian

Connects a reMarkable to an Obsidian vault, on a server you run yourself. Notebooks become notes, notes
become documents to write on, and text edited on either side reaches the other.

**Tested on the reMarkable Paper Pro Move only.** rMObsidian has not been run on any other model.

<p align="center">
  <img src="docs/screenshots/hero.png" alt="A note in Obsidian and the same note as a document on the reMarkable" width="100%">
</p>

| Part | What it is |
|---|---|
| **[rMObsidian Server](server)** | A Docker image that keeps a vault and a reMarkable's documents in step. Runs on any machine that is always on, for example a Raspberry Pi |
| **[rMObsidian reMarkable](remarkable)** | An entry under **More** in the reMarkable's file list that turns a sent note into a notebook you can type in, and back |
| **[rMObsidian Plugin](plugin)** | The settings screen in Obsidian: what syncs, status, conflicts side by side, removal rules and the trash |

> rMObsidian is an independent project. It is not affiliated with, endorsed by or sponsored by reMarkable AS or by
> Dynalist Inc., the makers of Obsidian. Their names are theirs and only say what the project connects. It does not
> use reMarkable's cloud: the reMarkable talks to [rmfakecloud](https://github.com/ddvk/rmfakecloud), a replacement you
> host yourself, and changing a reMarkable this way is at your own risk.

## How it was built

rMObsidian is made with Claude (Anthropic's AI): the code, the tests and this documentation. Every release runs on
the maintainer's own devices before it is published; the [compatibility table](#compatibility) lists them.

## Features

- **Notebooks become notes.** Notebooks in the reMarkable folders you choose appear in the vault: typed text as Markdown,
  every page as an image, your own notes above them.
- **Edit reMarkable text from Obsidian.** Change a page's text in the vault and the typed text on that reMarkable page
  changes: headings, lists, check boxes, bold and italic. Handwriting is never touched.
- **Notes become documents.** Notes in the vault folders you choose are sent as PDFs sized for the reMarkable's screen,
  in fonts with the reMarkable's own widths. What you write on them comes back as an ink note beside the original.
- **A note as a notebook.** One tap under **More** swaps a sent PDF for a notebook holding the note's text, so you
  can type on the reMarkable; edits go both ways, and one more tap turns it back.
- **Changed in both places.** When a note changes on the reMarkable and in Obsidian before the two could sync, you
  choose: be asked every time with both versions side by side, or have edits in different places joined.
- **Nothing is deleted behind your back.** Removals go to a trash on each side, a mass removal waits for your
  approval, and handwriting is always kept.
- **No account, no outside service.** The server talks only to your own cloud replacement and your own vault. The
  plugin makes no network connection at all.

## Quick start

rMObsidian needs a reMarkable in developer mode that syncs with [rmfakecloud](https://github.com/ddvk/rmfakecloud), and
a vault synced with [Self-hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync).
[docs/INSTALL.md](docs/INSTALL.md) has every step with its check; in short:

1. **Server.** Copy [`deploy/compose.example.yml`](deploy/compose.example.yml) and
   [`deploy/env.example`](deploy/env.example) to the machine that runs it, fill in the address of your cloud
   replacement, and start it: `docker compose up -d`. The image is `ghcr.io/maymipr/rmobsidian`.
2. **Plugin.** Install [BRAT](https://github.com/TfTHacker/obsidian42-brat) in Obsidian, add
   `MaymiPR/rMObsidian` as a beta plugin and enable it. Choose the folders to sync on its settings screen.
3. **reMarkable.** Download `rmobsidian-3.29.qmd` from the
   [latest release](https://github.com/MaymiPR/rMObsidian/releases/latest), put it into
   `/home/root/xovi/exthome/qt-resource-rebuilder/` on the reMarkable, and restart the mods.

Each release lists SHA-256 checksums in `SHA256SUMS.txt`, and its files carry GitHub build provenance attestations
(`gh attestation verify <file> --repo MaymiPR/rMObsidian`), so a download can be checked.

## Usage

- **Choose what syncs:** Settings, rMObsidian in Obsidian. Two folder pickers: vault folders sent to the reMarkable,
  reMarkable folders brought into the vault. A folder takes its parent's choice unless it has its own.
- **Write on a note:** open it on the reMarkable under `Obsidian/` and write. The ink comes back as
  `<note> (ink).md`.
- **Type in a note on the reMarkable:** hold the document in the file list, **More**, **Edit as notebook**.
  **Back to PDF** is in the same place. In Obsidian, the same switch is in the note's menu and the command palette.

  <img src="docs/screenshots/remarkable-more.png" alt="The More menu on the reMarkable, with Edit as notebook below a divider" width="420">

- **Settle a conflict:** the notice in Obsidian opens both versions side by side. Keep the reMarkable's, the vault's, or
  both.
- **Bring something back:** the reMarkable's own trash on the reMarkable; **Trash in this vault** on the plugin's screen.

## Compatibility

A combination is listed once it has run on a device. The Paper Pro Move is the only model it has run on; on another model, expect to find out
yourself what works.

| reMarkable | reMarkable software | Server on | Obsidian |
|---|---|---|---|
| reMarkable Paper Pro Move | 3.29.1.0 | Raspberry Pi 5 (arm64), Docker | 1.6.6 or later, desktop |

The server and the plugin do not depend on the reMarkable's model. The reMarkable part is written for one software version
and named after it; on another version it may do nothing.

## Building from source

Docker for the server, Node 22 for the plugin; the reMarkable part is one text file. The commands are in the
[build guide](docs/BUILDING.md).

## Contributing

Found a bug? Open an [issue](https://github.com/MaymiPR/rMObsidian/issues/new/choose) with the part, its version
and the reMarkable's software version. To change the code, read [CONTRIBUTING.md](CONTRIBUTING.md) for the tests, the
local check and the release steps. Changes per version are in [CHANGELOG.md](CHANGELOG.md).

## Security

The server holds a login to your cloud replacement and writes to your vault. A way to make it reach or change what
it should not is a security bug. Please report it privately, as described in [SECURITY.md](SECURITY.md), not in a
public issue.

## License

rMObsidian is open source under the [GNU Affero General Public License v3](LICENSE). The server's image builds
[rmapi](https://github.com/ddvk/rmapi) (AGPL-3.0) and uses [rmc](https://github.com/ricklupton/rmc) and
[rmscene](https://github.com/ricklupton/rmscene) (MIT), [WeasyPrint](https://weasyprint.org) (BSD-3-Clause) and the
Noto Sans and EB Garamond fonts (SIL Open Font License 1.1). `remarkable/rmobsidian-3.29.qmd` is GPL-3.0-only, written
after patches by Mitchell Scott ([xovi-qmd-extensions](https://github.com/rmitchellscott/xovi-qmd-extensions)).
[`.provenance`](.provenance) names every file that has an origin outside this repository.

reMarkable and Obsidian are names of their owners and are used only to say what the project connects.
