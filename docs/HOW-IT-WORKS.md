# How rmObsidian works

What the two parts in this repository do, what they need, and where the server comes in. Installing is in
[INSTALL.md](INSTALL.md); what the sync does with notes and notebooks is in
[rmfakecloud-rs's Obsidian guide](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/docs/usage/obsidian.md).

## Who does what

| Part | Runs | Does |
|---|---|---|
| The server, rmfakecloud-rs | On your own machine | Reads and writes the vault, makes PDFs and notebooks, keeps both sides in step |
| `remarkable/rmobsidian-3.29.qmd` | On the reMarkable | Adds entries under **More** that ask the server, or the reMarkable itself, to do something with the selected documents |
| The plugin | In Obsidian | Shows and changes the settings the server follows, and shows what the server reports |

Neither part here syncs anything. Without the server they do nothing.

## The reMarkable menu

The file is a patch for xovi's qt-resource-rebuilder. It is written for reMarkable software 3.29.1.0, and it works
together with the server's own Home cloud patch, which rmfakecloud-rs installs on a linked tablet and which holds
**Archive to server**. Without that patch the entries say **Install the cloud patches**.

It reads the server's address and a token from `/home/root/.config/rmobsidian/config.qml`. The server makes that
file. The token is made for the menu only, and making a new file stops the old one.

### Send to vault

**Send to vault as PDF** and **Send to vault as PNG** sit below the reMarkable's own **Send by email**. They show
once `config.qml` names the vault's address in `vaultAddress`, for documents that are on the reMarkable.

The reMarkable draws the document itself, as one PDF or as PNG images, and mails it to the vault's address. The
server takes that mail and puts the file into the vault under `Inbox/reMarkable/`. A document locked with a passcode
goes through **Send by email** instead.

### Convert

**Convert to notebook** shows on PDFs and **Convert to PDF** on notebooks, on any document and not only on notes
from the vault. Each entry asks for what the document becomes, so a second tap changes nothing more.

1. The reMarkable is told to sync, so the server has what was just written.
2. The entry asks the server for the other form of the document.
3. When the server agrees, the reMarkable is told to sync again, so the new document does not wait for the next sync.

When the server refuses, the entry shows its reason. When a convert fails after the server agreed, a notice says why.

### Several documents

Select documents in the list and open **More**. **Send to vault** takes all of them. **Convert** shows when every
selected document is of one kind. The server is asked for one document after the other, and one notice at the end
counts them and gives the reason for any that did not go.

## The plugin

The plugin makes no network connection. It writes one file in the vault, `reMarkable/rmObsidian settings.json`,
and reads one that the server writes, `reMarkable/rmObsidian status.json`. Self-hosted LiveSync carries both
between the device and the server. The server's web app has the same settings, so the plugin is optional.

Both files are found whatever the case of their names. Before the project's rename they were
`reMarkable/rMObsidian settings.json` and `reMarkable/rMObsidian status.json`; the server gives an old file the new
spelling once, and the plugin never renames them. The plugin writes the settings file under the spelling it finds, and
makes a new one only when neither spelling is in the vault or on the disk.

On its screen:

- two folder pickers, where a folder takes its parent's choice unless it has its own;
- the server's version and the time of its last pass, and **Pause everything**;
- what happens when a note is changed on the reMarkable and in Obsidian before the two could sync: be asked every
  time with both versions side by side, or have edits in different places joined;
- how things are removed, the removals that wait for approval, and **Trash in this vault**.

It adds four commands, also in a note's menu: compare a note changed in both places, edit a note on the reMarkable
as a notebook, turn it back into a document, and archive the note's reMarkable copy on the server.

It also styles notebooks in the vault: page images keep their place while they update, a notebook's note shows its
pages at a readable size, and the folders of page images stay out of the file list.

## What is never deleted

A note deleted or renamed in the vault never deletes handwriting: a renamed note keeps its document, and a document
written on goes to `Obsidian/Archive`. Removals go to a trash on each side, and a mass removal waits for approval.
The server does this; the plugin shows it.
