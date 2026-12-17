# Installing rMObsidian

Every step to a working installation: the vault connected to the server, the reMarkable part and the plugin. Each
step names the machine it runs on, says what its commands do and ends with a check. Updating and what to look at
when a check fails are at the end.

The server is [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs), the cloud replacement the reMarkable syncs
with. It keeps the vault and the reMarkable in step itself; nothing else runs beside it.

## What you need

| | Needed | Where it is described |
|---|---|---|
| A server | rmfakecloud-rs, running and reachable by the reMarkable over HTTPS | [its install guide](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/docs/INSTALL.md) |
| A reMarkable | A reMarkable in developer mode that syncs with that server, with xovi and its qt-resource-rebuilder extension | [xovi extensions](https://github.com/asivery/rm-xovi-extensions) |
| A vault | An Obsidian vault synced with Self-hosted LiveSync to a CouchDB the server can reach | [Self-hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync) |

The reMarkable part is written for reMarkable software 3.29. The README's compatibility table lists what has run on
a device.

rMObsidian has been tested on the reMarkable Paper Pro Move only. On another model the steps may differ, and parts
may not work.

The machines are named `[computer]` (where you sit, with Obsidian and a browser) and `[reMarkable]` (reached from the
computer over SSH).

## Step 1 `[computer]` Connect the vault

1. In Obsidian, open **Settings**, **Self-hosted LiveSync**, **Setup**, and choose **Copy current settings as a new
   setup URI**. Pick a passphrase for the URI.
2. In the server's web app, open **Integrations**, **Add integration**, and choose **Obsidian vault**. Paste the URI
   and the passphrase of the URI, then **Connect the vault**.

The server opens the vault's database before it keeps anything, and says what is wrong when it cannot. Its
[Obsidian guide](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/docs/usage/obsidian.md#connect) describes the
case of a database that runs beside the server.

**Check:** the Obsidian page opens and its status reads **Running**.

## Step 2 `[computer]` Choose what syncs

On the Obsidian page, **Choose folders** beside **Send to the reMarkable** and beside **Bring into the vault**.
Nothing syncs until a folder is chosen.

**Check:** a note of a chosen vault folder appears on the reMarkable under `Obsidian/` after its next sync, and a
notebook of a chosen reMarkable folder appears in the vault under `reMarkable/`.

## Step 3 `[computer]` The entries in the reMarkable's menu

The entries **Send to vault as PDF**, **Send to vault as PNG**, **Convert to notebook** and **Convert to PDF**
under **More** are one file, `rmobsidian-3.29.qmd`, with a settings file that holds the server's address and a
token. They work together with the server's own Home cloud patch, which rmfakecloud-rs installs on the reMarkable
when the tablet is linked and which holds **Archive to server**; without it they say **Install the cloud patches**.

A tablet linked to the server (rmfakecloud-rs, **Devices**, **Link**) needs no commands: on the Obsidian page, open
**Switch notes on the reMarkable** and choose **Install Send to vault**. The server writes both files with a new token
and shows the installed version. Without the link:

1. On the Obsidian page, open **Switch notes on the reMarkable** and choose **Download the files**. `config.qml` and
   `rmobsidian-3.29.qmd`, at the commit the server is made for, land in the downloads folder. The token in
   `config.qml` is made for the menu only; making a new file stops the old one. The same file is also in this
   repository's [releases](https://github.com/MaymiPR/rMObsidian/releases), under **Assets**.
2. Open a terminal in the folder the files are in.
3. Give the page the reMarkable's address (`10.11.99.1` over the USB cable) and copy the commands it shows. They run
   in a terminal on this computer and ask for the reMarkable's SSH password, which the reMarkable shows under
   **Settings**, **Help**, **About**, **Copyrights and licenses**:

   ```sh
   ssh root@10.11.99.1 "mkdir -p /home/root/.config/rmobsidian /home/root/xovi/exthome/qt-resource-rebuilder"
   scp config.qml rmobsidian-3.29.qmd root@10.11.99.1:/tmp/
   ssh root@10.11.99.1 "cd /tmp && mv config.qml /home/root/.config/rmobsidian/ && chmod 600 /home/root/.config/rmobsidian/config.qml && mv rmobsidian-3.29.qmd /home/root/xovi/exthome/qt-resource-rebuilder/"
   ```

   - [`ssh`](https://man.openbsd.org/ssh) runs a command on the reMarkable: the first makes the two folders, the
     last moves the files into them and makes `config.qml` readable by the reMarkable's own user only
     ([`chmod 600`](https://www.gnu.org/software/coreutils/manual/html_node/chmod-invocation.html)), since it holds
     the token.
   - [`scp`](https://man.openbsd.org/scp) copies the two files to the reMarkable.

4. Restart the mods the way you start them, and rebuild the hashtable when the tool that manages them offers it.

Without the page, `config.qml` can be written by hand from
[`remarkable/config.example.qml`](../remarkable/config.example.qml). One of its lines is optional: `vaultAddress`,
the address the server takes mail for the vault at, brings the two **Send to vault** entries.

**Check:** hold a document inside `Obsidian/` in the reMarkable's file list and open **More**: below a divider it
shows **Convert to notebook**. Tap it; after the next sync the document is a notebook holding the note's text, and the
**Switch notes on the reMarkable** page says when the reMarkable last asked.

## Step 4 `[computer]` The plugin (optional)

The plugin shows the settings of Step 2 inside Obsidian, with the status, conflicts side by side and the trash. The
server works the same without it.

1. In Obsidian, install **BRAT** from Community plugins and enable it.
2. Run the command **BRAT: Add a beta plugin for testing**, enter `MaymiPR/rMObsidian`, and let it enable the
   plugin. [BRAT's guide](https://github.com/TfTHacker/obsidian42-brat#readme) describes the command; BRAT also keeps
   the plugin up to date.
3. Open Settings, rMObsidian.

The plugin also styles notebooks in the vault: page images keep their place while they update, a notebook's note
shows its pages at a readable size, and the folders of page images stay out of the file list.

On a phone the steps are the same. Without BRAT, download `main.js`, `manifest.json` and `styles.css` from the
newest release into `.obsidian/plugins/rmobsidian/` in the vault and enable the plugin.

**Check:** the status box at the top of the plugin's screen names the server's version and the time of its last
pass.

## Updating

| Part | How |
|---|---|
| Server | As rmfakecloud-rs's install guide describes; the Obsidian page's status names the version that runs |
| Plugin | BRAT updates it; or its command **Check for updates to all beta plugins** |
| reMarkable | Replace the `.qmd` file when a release says it changed, and restart the mods. After a software update of the reMarkable, wait for a file named for the new version |

## Moving from the rMObsidian Server

Earlier versions of rMObsidian had a server of their own, a Docker image beside rmfakecloud. It is retired. The
server's Obsidian guide describes
[the move](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/docs/usage/obsidian.md#moving-from-the-rmobsidian-server):
stop the rMObsidian Server, connect the vault, and bring over its `state.json` once, so nothing is brought in or
sent twice. The plugin and the `.qmd` file stay; the reMarkable needs a `config.qml` made by Step 3.

## When a check fails

| Sign | Look at |
|---|---|
| The vault does not connect | The message under the form: a database LiveSync has not set up yet, a wrong passphrase, or an address the server cannot reach |
| The plugin says "Waiting for the server" | The Obsidian page of the server's web app: its status and **Recent activity**. LiveSync has to run on this device to bring the server's status file here |
| Nothing arrives in the vault or on the reMarkable | No folder is chosen (Step 2), or **Pause everything** is on |
| **Convert to notebook** is missing | The `.qmd` file is not in the folder of Step 3, the mods were not restarted, or the reMarkable's software is not the version the file is named for |
| An entry answers "The server refused the token" | A newer `config.qml` was made since: put the newest one on the reMarkable (Step 3) |
| An entry answers "Cannot reach the server" | The address in `config.qml`: from any machine, [`curl`](https://curl.se/docs/manpage.html) `https://cloud.example.com/obsidian/api/health` (with your server's address) answers `{"ok":true}` |
| An entry answers "Let it sync, then try again" | The server has not seen the document yet: wait for the reMarkable's next sync |
| Removals "wait for approval" | More than five things disappeared at once. The Obsidian page and the plugin list them: approve, or find out why they are gone |
