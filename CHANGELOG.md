# Changelog

User-facing changes per version, newest first. `## Unreleased` collects the next release; `scripts/bump_version.py`
adds `## x.y.z (date)` under it, and `scripts/release_notes.py` publishes that section as the release notes. Under
each version: `### Highlights` (prose, optional), then `### New`, `### Improved`, `### Fixed`, `### Known issues`,
each only when it has content, with bullets `- **Topic:** what changed, naming the part`.

## Unreleased

### Highlights

The first public release: the reMarkable part and the plugin, installed from this repository's releases. The server
is [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs), which syncs the vault itself.

### New

- **The server is rmfakecloud-rs (Server):** the rmObsidian Server, a Docker image that ran beside the cloud
  replacement, is retired and its code is no longer in this repository. rmfakecloud-rs does all of its work itself:
  connect the vault under **Integrations** in its web app, which also makes `config.qml` for the reMarkable. The
  entries below marked Server describe what it does. To move, stop the rmObsidian Server and bring its `state.json`
  over once, as [docs/INSTALL.md](docs/INSTALL.md) describes; the image `ghcr.io/maymipr/rmobsidian` gets no new
  versions.
- **Send to vault (reMarkable menu):** two new entries under **More**, below **Send by email**, mail one document
  to the vault with one tap and no address to type: **Send to vault as PDF** and **Send to vault as PNG**, each as
  the reMarkable draws it itself. They show once `config.qml` names the vault's address in `vaultAddress`. Each has
  its own icon, a page or a picture with a paper plane leaving it, held in the menu file.
- **Convert any document (reMarkable menu):** the switch entries read **Convert to notebook** and **Convert to
  PDF**, and show on every PDF and notebook, not only inside `Obsidian/`.
- **Sync at once (reMarkable menu):** the reMarkable is told to sync before a convert is asked for, so the server
  does not wait for what was just written, and again after a convert or **Archive to server**.
- **Clearer answers (reMarkable menu):** the convert entries say "Let it sync, then try again" when the server has
  not seen the document yet, "Syncing is paused" while everything is paused, and the server's own reason when it
  refuses, where all read "Not a note sent from Obsidian" before.
- **A convert that fails says so (reMarkable menu):** the server carries a convert out after it has answered, so one
  that failed then showed nothing. The reMarkable now asks the server what became of it, also after the menu has
  closed, and shows the reason as a notice.
- **Several documents at once (reMarkable menu):** with several documents selected, **Send to vault as PDF**,
  **Send to vault as PNG** and **Archive to server** take all of them, and **Convert to PDF** or **Convert to
  notebook** shows when every selected document is of one kind. The server is asked for one document after the
  other; one notice at the end counts them and gives the reason for any that did not go.
- **Archive to server moves to the server's patch (reMarkable menu):** the entry that archives is no longer this
  project's. It is part of the Home cloud patch that rmfakecloud-rs installs on the reMarkable, and the two icon
  files `archive-cloud.svg` and `archive-server.svg` are gone from this repository and its releases. **Send to
  vault** and **Convert** stay here, work together with that patch, and say **Install the cloud patches** without
  it.
- **Order of the menu (reMarkable menu):** the sending entries come first, then the archive entries, then the
  convert entry, each group below a divider. The entry that archives reads **Archive to server**.
- **Notebooks in the vault (Server):** notebooks in chosen reMarkable folders become notes, with typed text as Markdown
  and each page as an image.
- **Text back to the reMarkable (Server):** editing a page note's text changes the typed text on that reMarkable page.
- **Notes on the reMarkable (Server):** notes in chosen vault folders are sent as PDFs sized for the reMarkable, and
  what is written on them is shown at the end of the same note, under **Handwriting**.
- **A note as a notebook (Server, reMarkable, Plugin):** a sent note is switched to a notebook and back, from the
  reMarkable's **More** menu or from Obsidian, and kept in step while it is a notebook.
- **Settings screen (Plugin):** folders to sync, pause, status, conflicts with a side-by-side compare, removal
  rules, the trash, and list numbers shown as the reMarkable counts them.
- **Notebooks in the file list (Plugin):** page images keep their place while they update, a notebook's note shows
  its pages at a readable size, and the folders of page images are hidden.
- **Conflicts (Server, Plugin):** a note changed in both places is asked about or joined, as the setting says,
  including a page the reMarkable merged by itself while it was offline.
- **Removing and deleting (Server, Plugin):** removals go to a trash on each side; a mass removal waits for approval.
- **Archive on the server (Plugin, reMarkable menu):** with rmfakecloud as the server, a note's reMarkable copy can be
  put in rmfakecloud's Archive: **Archive on the server** in a note's right-click menu or the command palette, and in
  the reMarkable's **More** menu for any one held document, right below the reMarkable's own archive entry and with
  its icon. The note stays in the vault and no longer syncs; restored from rmfakecloud's Archive, it syncs again.
- **List numbers (Plugin):** with "Show list numbers as the reMarkable does", nested numbered lists show 1. at the
  first level, a. at the second and i. at the third, as on the reMarkable, while you edit and in reading view.
- **Empty folders (Plugin):** empty folders inside the vault's reMarkable folder are removed, such as one left
  after deleting its last note by hand; LiveSync syncs notes, not folders, so the server can not see them.
- **Archive icons (reMarkable menu):** the reMarkable's archive entry shows a cloud with an arrow, and **Archive on
  the server** a server with an arrow, so the two read apart; each falls back to the reMarkable's own icon.
- **Archive icons (reMarkable menu):** the icons are files beside `config.qml` (`archive-cloud` and `archive-server`,
  in `remarkable/`), since the menu does not draw an icon written into the menu file; without them nothing changes.
- **Archive icons (reMarkable menu):** the menu's icons go through the reMarkable's own image provider, which knows
  only its own icons; the picture inside each archive entry's icon is now set to the file instead, so the cloud and
  server icons show.
- **One switch per tap (reMarkable menu):** the two switch entries ask the server for what the
  document becomes, a notebook or a PDF, in place of "the other one". A tap repeated before the reMarkable has synced
  changes nothing more, where each one made a new document before; the notice then reads "Already a notebook,
  syncing" or "Already a PDF, syncing".
- **The menu file loads again (reMarkable):** a `//` in a pattern in `rmobsidian-3.29.qmd` was read by xovi's
  qmldiff as a comment, so the reMarkable dropped the whole file and every rmObsidian entry left the More menu.
  `scripts/check_qmd.py` now reads the file as qmldiff does (comments, and where a value ends), in the check and
  in CI; the icon handlers are written with braces, which qmldiff needs.

### Improved

- **The vault's two files (Plugin):** `reMarkable/rmObsidian settings.json` and `reMarkable/rmObsidian status.json`,
  found whatever the case of their names, so a vault that still has the `rMObsidian` spelling keeps its settings. The
  server renames the files; the plugin makes a new settings file only when no spelling of it is there.

### Known issues

- **Offline edits that only delete:** a page the reMarkable merged by itself is recognised by the text it typed. An
  offline edit that only removed text, or only changed bold and italic, is taken as merged.
- **List numbers in a PDF export (Plugin):** Obsidian's PDF export shows the typed numbers.
