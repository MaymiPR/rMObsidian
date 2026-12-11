# Installing rMObsidian

Every step to a working installation: the server, the plugin and the reMarkable part. Each step names the machine it
runs on, says what its commands do and ends with a check. Updating, the server's settings and what to look at when
a check fails are at the end.

## What you need

| | Needed | Where it is described |
|---|---|---|
| A reMarkable | A reMarkable in developer mode that syncs with rmfakecloud, with xovi and its qt-resource-rebuilder extension | [rmfakecloud](https://ddvk.github.io/rmfakecloud/), [xovi extensions](https://github.com/asivery/rm-xovi-extensions) |
| A vault | An Obsidian vault synced with Self-hosted LiveSync to a CouchDB you run | [Self-hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync) |
| A server machine | Any machine that is always on, with Docker and its Compose plugin, that can reach rmfakecloud and CouchDB | [Docker Engine](https://docs.docker.com/engine/install/) |
| For the switch on the reMarkable | An HTTPS address the reMarkable can reach, in front of the server's port 8080 | your reverse proxy |

The reMarkable part is written for reMarkable software 3.29. The README's compatibility table lists what has run on a
device.

rMObsidian has been tested on the reMarkable Paper Pro Move only. On another model the steps may differ, and parts may not
work.

The machines are named `[server]` (the machine that runs Docker), `[computer]` (where you sit, with Obsidian) and
`[reMarkable]` (a shell on the reMarkable, over SSH).

## Step 1 `[server]` Folders

```sh
mkdir -p ~/rmobsidian && cd ~/rmobsidian
mkdir -p bridge vault state rmobsidian-state rmapi templates
git clone https://github.com/vrtmrz/livesync-bridge
sudo chown -R 1993:1993 bridge vault state rmobsidian-state rmapi
```

- `mkdir -p` makes the service's folder and, inside it, one folder per thing a container keeps: the bridge's
  configuration and state, the vault as plain files, the server's memory, its login, and the reMarkable's page templates.
- [`git clone`](https://git-scm.com/docs/git-clone) fetches LiveSync Bridge, which is built on this machine: it
  publishes no image.
- [`chown`](https://www.gnu.org/software/coreutils/manual/html_node/chown-invocation.html) gives the folders to user
  1993, the unprivileged user both containers run as. `templates` stays yours: it is only read.

**Check:** `ls -ln` shows `1993 1993` on the five folders.

## Step 2 `[server]` The bridge's configuration

LiveSync Bridge turns the vault's database into plain files and back. Copy
[`deploy/bridge-config.example.json`](../deploy/bridge-config.example.json) to `bridge/config.json` and fill in the
address of your CouchDB, the database name, its user and password, and the vault's end-to-end passphrase (twice).
The fields are described in [LiveSync Bridge's README](https://github.com/vrtmrz/livesync-bridge#readme).

```sh
sudo chown 1993:1993 bridge/config.json
sudo chmod 600 bridge/config.json
```

The file holds two passwords, so only the container's user may read it.

**Check:** `sudo python3 -m json.tool bridge/config.json >/dev/null && echo "JSON OK"` prints `JSON OK`.

## Step 3 `[computer]` The reMarkable's page templates

Page images are drawn over the template each page uses. The templates are reMarkable's and are not part of this
project: copy them from your own reMarkable, connected by USB.

```sh
mkdir rm-templates
scp 'root@10.11.99.1:/usr/share/remarkable/templates/*.template' rm-templates/
scp rm-templates/*.template <user>@<server>:rmobsidian/templates/
```

[`scp`](https://man.openbsd.org/scp) copies over SSH: first from the reMarkable (10.11.99.1 is its address over USB) to
this computer, then to the server. Without templates the server still works; page images then have no lines or grid.

**Check:** on the server, `ls ~/rmobsidian/templates | wc -l` prints more than 0.

## Step 4 `[server]` compose.yml and .env

Copy [`deploy/compose.example.yml`](../deploy/compose.example.yml) to `~/rmobsidian/compose.yml` and set
`RMAPI_HOST` to the address of your rmfakecloud. Then create `.env` from
[`deploy/env.example`](../deploy/env.example):

```sh
cd ~/rmobsidian
umask 077
vi .env
umask 022
```

[`umask 077`](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/umask.html) makes the file the editor
creates readable by you alone; `umask 022` puts the usual setting back. Give `.env` the content of `env.example` and set `RMOBSIDIAN_API_TOKEN` to a password of 32
or more letters and digits from your password manager. It is the password for the switch on the reMarkable (Step 7).

**Check:** `docker compose config >/dev/null && echo "compose OK"` prints `compose OK`
([`config`](https://docs.docker.com/reference/cli/docker/compose/config/) reads the file and reports a mistake in
it), and `ls -l .env` starts with `-rw-------`.

## Step 5 `[server]` Start the bridge, pair the server, start the server

```sh
docker compose up -d --build livesync-bridge
docker compose logs -f --tail 30 livesync-bridge
```

[`up -d --build`](https://docs.docker.com/reference/cli/docker/compose/up/) builds the bridge's image and starts it
in the background; [`logs -f`](https://docs.docker.com/reference/cli/docker/compose/logs/) follows what it prints
(Ctrl+C stops following, not the container).

**Check:** the vault's notes appear as files under `vault/`.

Give the server its own login to rmfakecloud. On rmfakecloud's web page, generate a one-time code, then:

```sh
docker compose run --rm --entrypoint rmapi rmobsidian
```

[`run --rm --entrypoint rmapi`](https://docs.docker.com/reference/cli/docker/compose/run/) starts the server's image
once with [rmapi](https://github.com/ddvk/rmapi) in place of the server, and removes the container afterwards.
rmapi asks for the code, stores a device token in `rmapi/rmapi.conf` and opens its prompt: `ls` lists the reMarkable's
folders, `exit` leaves. From then on the server uses that token.

```sh
docker compose up -d rmobsidian
docker compose logs -f --tail 30 rmobsidian
```

**Check:** the log shows a first pass without `ERROR`, and the vault gets the file
`reMarkable/rMObsidian status.json`.

## Step 6 `[computer]` The plugin

1. In Obsidian, install **BRAT** from Community plugins and enable it.
2. Run the command **BRAT: Add a beta plugin for testing**, enter `MaymiPR/rMObsidian`, and let it enable the
   plugin. [BRAT's guide](https://github.com/TfTHacker/obsidian42-brat#readme) describes the command; BRAT also keeps
   the plugin up to date.
3. Open Settings, rMObsidian. Choose the vault folders to send to the reMarkable and the reMarkable folders to bring into
   the vault.
4. Optional: copy [`obsidian/remarkable-pages.css`](../obsidian/remarkable-pages.css) into the vault's
   `.obsidian/snippets/` and switch it on under Settings, Appearance, CSS snippets. It hides the page images'
   folders and tightens the page list of a notebook's note.

On a phone the steps are the same. Without BRAT, download `main.js`, `manifest.json` and `styles.css` from the
latest release into `.obsidian/plugins/rmobsidian/` in the vault and enable the plugin.

**Check:** the status box at the top of the plugin's screen names the server's version and the time of its last
pass, and a notebook from a chosen reMarkable folder appears under `reMarkable/` in the vault.

## Step 7 `[reMarkable]` The switch: a note as a notebook, and back

The reMarkable asks the server for the switch over HTTPS. Put your reverse proxy in front of the server's port 8080
under a name the reMarkable can resolve, for example `rmobsidian.example.com`.

**Check:** from any machine, `curl https://rmobsidian.example.com/api/health` answers `{"ok": true}`.

On the reMarkable, write the address and the token of Step 4 into the switch's settings file:

```sh
mkdir -p /home/root/.config/rmobsidian
vi /home/root/.config/rmobsidian/config.qml
chmod 600 /home/root/.config/rmobsidian/config.qml
```

The file's content is [`remarkable/config.example.qml`](../remarkable/config.example.qml) with your address and token.
`chmod 600` keeps the token readable by the reMarkable's own user only.

Download `rmobsidian-3.29.qmd` from the
[latest release](https://github.com/MaymiPR/rMObsidian/releases/latest), copy it into
`/home/root/xovi/exthome/qt-resource-rebuilder/` on the reMarkable, and restart the mods (rebuild the hashtable when
the tool that manages your mods offers it).

**Check:** hold a document inside `Obsidian/` in the reMarkable's file list and open **More**: below a divider it shows
**Edit as notebook**. Tap it; within a few seconds the document is a notebook holding the note's text.

## Updating

| Part | How |
|---|---|
| Server | `docker compose up -d` in its folder: `pull_policy: always` fetches the newest release. The plugin's status box shows the new version |
| Plugin | BRAT updates it; or its command **Check for updates to all beta plugins** |
| reMarkable | Replace the `.qmd` file when a release says it changed, and restart the mods. After a software update of the reMarkable, wait for a file named for the new version |

## Settings of the server

Set under `environment:` in `compose.yml`, in the list form `- NAME=value`.

| Variable | Default | Meaning |
|---|---|---|
| `RMAPI_HOST` | none | The address of your rmfakecloud |
| `RMOBSIDIAN_API_TOKEN` | empty | Password for the API behind the switch, set in `.env`. Under 32 characters the API stays off |
| `INTERVAL_SECONDS` | 120 | Seconds between looks at the reMarkable's file list |
| `FORMAT_DELAY_SECONDS` | 10 | Wait before bold and italic follow new text |
| `WRITEBACK_SETTLE` | 3 | Seconds a page note must be unchanged before its text is sent |
| `WRITEBACK_FOLDERS` | `*` | reMarkable folders where text may be written back, comma-separated |
| `SEND_SETTLE_SECONDS` | 10 | Seconds a vault note must be unchanged before its PDF is sent |
| `TEMPLATE_OPACITY` | 0.3 | How strongly templates show under the ink in page images |
| `INK_PDF_SCALE`, `INK_PDF_OFFSET_Y` | 1.004, 1.0 | Where the reMarkable places a PDF page under the ink. Change only if ink lands beside the words |
| `EDIT_TAG` | `Edit` | The tag on a sent PDF that also asks for a notebook, for a reMarkable without the menu entry |
| `TRASH_DAYS` | 30 | How long removed notes stay in `reMarkable/Trash` |
| `REMOVAL_BRAKE` | 5 | More removals than this in one pass, following from something having disappeared, wait for approval in the plugin |
| `STATUS_EVERY_SECONDS` | 300 | How often the status file is rewritten when nothing changed |
| `KUMA_PUSH_URL` | empty | An Uptime Kuma push address, called after a good pass, at most once a minute |

What the user chooses (folders, conflicts, removal rules) is set in the plugin, not here.

## When a check fails

| Sign | Look at |
|---|---|
| The plugin says "Waiting for the server" | `docker compose logs --tail 40 rmobsidian`. No pass: the login (`rmapi/rmapi.conf` missing or `RMAPI_HOST` wrong). Passes but no status in the vault: the bridge (`docker compose logs --tail 40 livesync-bridge`) |
| Nothing arrives in the vault | The folder is not chosen in the plugin, or the vault's files under `vault/` are not owned by user 1993 |
| The log says the reMarkable's list is empty | rmfakecloud answered with nothing; the server changes nothing in that pass. Check the cloud replacement |
| **Edit as notebook** is missing | The `.qmd` file is not in the folder of Step 7, the mods were not restarted, or the reMarkable's software is not the version the file is named for |
| The switch answers with an error notice | `curl` the health address from Step 7; then the token in `config.qml` against `.env` |
| Removals "wait for approval" | More than `REMOVAL_BRAKE` things disappeared at once. The plugin lists them: approve, or find out why they are gone |
