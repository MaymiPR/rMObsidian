<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/branding/rmobsidian-banner-dark.svg">
    <img src="docs/branding/rmobsidian-banner-light.svg" alt="rMObsidian: your Obsidian notes on reMarkable, and back" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/MaymiPR/rMObsidian/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/MaymiPR/rMObsidian?color=5B45C9&label=release"></a>
  <a href="https://github.com/MaymiPR/rMObsidian/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/MaymiPR/rMObsidian/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Parts: reMarkable, Plugin" src="https://img.shields.io/badge/parts-Remarkable%20%7C%20Plugin-241d4d">
  <img alt="reMarkable software: 3.29" src="https://img.shields.io/badge/reMarkable%20software-3.29-241d4d">
  <img alt="Tested on: Paper Pro Move" src="https://img.shields.io/badge/tested%20on-Paper%20Pro%20Move-241d4d">
  <a href="LICENSE"><img alt="License: AGPL v3" src="https://img.shields.io/badge/license-AGPL--3.0-5B45C9"></a>
  <a href="https://claude.com/claude-code"><img alt="Built with Claude Code" src="https://img.shields.io/badge/built%20with-Claude%20Code-D97757?logo=claude&logoColor=white"></a>
</p>

# rMObsidian

Connects a reMarkable to an Obsidian vault, on a server you run yourself. Notebooks become notes, notes
become documents to write on, and text edited on either side reaches the other. The server is
[rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs), the cloud replacement the reMarkable syncs with: it
does the syncing itself. This repository holds the two parts that run elsewhere, on the reMarkable and in Obsidian.

**Tested on the reMarkable Paper Pro Move only.** rMObsidian has not been run on any other model.

<p align="center">
  <img src="docs/screenshots/hero.png" alt="A note in Obsidian and the same note as a document on the reMarkable" width="100%">
</p>

| Part | What it is |
|---|---|
| **[The server](https://github.com/MaymiPR/rmfakecloud-rs)** | rmfakecloud-rs keeps the vault and the reMarkable's documents in step. Connect the vault under **Integrations** in its web app; [its Obsidian guide](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/docs/usage/obsidian.md) describes everything it does |
| **[rMObsidian reMarkable](remarkable)** | Entries under **More** in the reMarkable's file list: send a document to the vault as the PDF or the PNG images the reMarkable draws, put a document into the server's archive, and convert a PDF into a notebook you can type in, and back |
| **[rMObsidian Plugin](plugin)** | The settings screen in Obsidian: what syncs, status, conflicts side by side, removal rules and the trash. Optional: the server's web app has the same settings |

> rMObsidian is an independent project. It is not affiliated with, endorsed by or sponsored by reMarkable AS or by
> Dynalist Inc., the makers of Obsidian. Their names are theirs and only say what the project connects. It does not
> use reMarkable's cloud: the reMarkable talks to [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs), a
> replacement you host yourself, and changing a reMarkable this way is at your own risk.

## How it was built

rMObsidian is made with Claude (Anthropic's AI): the code, the tests and this documentation. Every release runs on
the maintainer's own devices before it is published; the [compatibility table](#compatibility) lists them.

## Features

- **Notebooks become notes.** Notebooks in the reMarkable folders you choose appear in the vault: typed text as Markdown,
  every page as an image, your own notes above them.
- **Edit reMarkable text from Obsidian.** Change a page's text in the vault and the typed text on that reMarkable page
  changes: headings, lists, check boxes, bold and italic. Handwriting is never touched.
- **Notes become documents.** Notes in the vault folders you choose are sent as PDFs sized for the reMarkable's screen,
  in fonts with the reMarkable's own widths. What you write on them is shown at the end of the same note.
- **A note as a notebook.** One tap under **More** swaps a sent PDF for a notebook holding the note's text, so you
  can type on the reMarkable; edits go both ways, and one more tap turns it back.
- **Any document, either form.** **Convert to notebook** and **Convert to PDF** under **More** switch any PDF or
  notebook on the reMarkable, not only notes from the vault; nothing written on either form is lost.
- **Straight into the vault.** **Send to vault as PDF** or **as PNG** under **More** puts a document into the vault's
  `Inbox/reMarkable/` with one tap, drawn by the reMarkable itself. Several selected documents go at once.
- **Changed in both places.** When a note changes on the reMarkable and in Obsidian before the two could sync, you
  choose: be asked every time with both versions side by side, or have edits in different places joined.
- **Nothing is deleted behind your back.** Removals go to a trash on each side, a mass removal waits for your
  approval, and handwriting is always kept.
- **No account, no outside service.** The server reads and writes only your own vault. The plugin makes no network
  connection at all.

## Quick start

rMObsidian needs a reMarkable in developer mode that syncs with
[rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs), and a vault synced with
[Self-hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync). [docs/INSTALL.md](docs/INSTALL.md) has every
step with its check; in short:

1. **Server.** In rmfakecloud-rs's web app, **Integrations**, **Add integration**, **Obsidian vault**: paste
   LiveSync's setup URI. Then choose the folders to sync on the Obsidian page that opens.
2. **reMarkable.** On that page, **Switch notes on the reMarkable**: with the tablet linked to the server,
   **Install Send to vault** puts the menu entries on it with one button. Otherwise **Download the files** gives
   `config.qml` and `rmobsidian-3.29.qmd`, with the commands that copy them to the reMarkable. Restart the mods.
3. **Plugin (optional).** Install [BRAT](https://github.com/TfTHacker/obsidian42-brat) in Obsidian, add
   `MaymiPR/rMObsidian` as a beta plugin and enable it. It shows the same settings inside Obsidian.

Each release lists SHA-256 checksums in `SHA256SUMS.txt`, and its files carry GitHub build provenance attestations
(`gh attestation verify <file> --repo MaymiPR/rMObsidian`), so a download can be checked.

## Usage

- **Choose what syncs:** the Obsidian page of the server's web app, or Settings, rMObsidian in Obsidian. Two folder
  pickers: vault folders sent to the reMarkable, reMarkable folders brought into the vault. A folder takes its
  parent's choice unless it has its own.
- **Write on a note:** open it on the reMarkable under `Obsidian/` and write. The handwriting is shown at the end of
  the note, under **Handwriting**.
- **Type in a note on the reMarkable:** hold the document in the file list, **More**, **Convert to notebook**.
  **Convert to PDF** is in the same place, on any PDF or notebook. In Obsidian, the same switch is in the note's
  menu and the command palette. Each entry asks for what the document becomes, so a second tap changes nothing more.
  The reMarkable is told to sync before the server is asked and again when it agrees, so the server has what was
  just written and the new document does not wait for the next sync. When the server refuses, the entry shows its
  reason; when a convert fails after the server agreed, a notice says why.

  <img src="docs/screenshots/remarkable-more.png" alt="The More menu on the reMarkable, with the convert entry below a divider" width="420">

- **Settle a conflict:** the notice in Obsidian opens both versions side by side. Keep the reMarkable's, the vault's, or
  both.
- **Send a document to the vault:** **More**, **Send to vault as PDF** or **Send to vault as PNG**, below **Send by
  email**. The reMarkable draws the document itself, exactly as it shows it, as one PDF or as PNG images, and mails
  it to the vault's address, which the server puts into the vault under `Inbox/reMarkable`. The entries are there
  for documents that are on the reMarkable, once `config.qml` names the address (`vaultAddress`); a document locked
  with a passcode goes through **Send by email**.
- **Put a document away:** **More**, **Archive to server**. That entry is the server's own, from the Home cloud
  patch that rmfakecloud-rs installs on the reMarkable; this project's entries need that patch and say **Install the
  cloud patches** without it.
- **Several documents at once:** select them in the list and open **More**. **Send to vault** takes all of them;
  **Convert to PDF** or **Convert to notebook** shows when every selected document is of one kind. The server is
  asked for one document after the other, and one notice at the end counts them and gives the reason for any that
  did not go.
- **Bring something back:** the reMarkable's own trash on the reMarkable; **Trash in this vault** on the plugin's screen.

## Compatibility

A combination is listed once it has run on a device. The Paper Pro Move is the only model it has run on; on another model, expect to find out
yourself what works.

| reMarkable | reMarkable software | Server | Obsidian |
|---|---|---|---|
| reMarkable Paper Pro Move | 3.29.1.0 | rmfakecloud-rs on a Raspberry Pi 5 (arm64), Docker | 1.6.6 or later, desktop |

The plugin does not depend on the reMarkable's model. The reMarkable part is written for one software version and
named after it; on another version it may do nothing.

## Building from source

Node 22 for the plugin; the reMarkable part is one text file. The commands are in the
[build guide](docs/BUILDING.md). The server is built from
[its own repository](https://github.com/MaymiPR/rmfakecloud-rs).

## Contributing

Found a bug? Open an [issue](https://github.com/MaymiPR/rMObsidian/issues/new/choose) with the part, its version
and the reMarkable's software version. To change the code, read [CONTRIBUTING.md](CONTRIBUTING.md) for the tests, the
local check and the release steps. Changes per version are in [CHANGELOG.md](CHANGELOG.md).

## Security

**What it protects.** The Obsidian plugin makes no network request and holds no secret: it writes a settings file in
the vault, which the server follows. The vault's CouchDB login and passphrase stay on the server. On the reMarkable,
the menu entry's token is kept in a file only the tablet's own user can read. A note deleted or renamed in the vault
never deletes handwriting: a renamed note keeps its document, and a document written on goes to `Obsidian/Archive`.

**What it does not.** The server (rmfakecloud-rs) holds the vault's login and acts on the vault: what it protects is
in [its README](https://github.com/MaymiPR/rmfakecloud-rs#security). A mod on the reMarkable runs as root and can read
the token.

**What you do.** Install the menu entry from the server's Obsidian page or from this project's releases only.

A way to make the reMarkable part or the plugin reach or change what it should not is a security bug. Please report
it privately, as described in [SECURITY.md](SECURITY.md), not in a public issue.

## License

rMObsidian is open source under the [GNU Affero General Public License v3](LICENSE).
`remarkable/rmobsidian-3.29.qmd` is GPL-3.0-only, written
after patches by Mitchell Scott ([xovi-qmd-extensions](https://github.com/rmitchellscott/xovi-qmd-extensions)).
[`.provenance`](.provenance) names every file that has an origin outside this repository.

reMarkable and Obsidian are names of their owners and are used only to say what the project connects.
