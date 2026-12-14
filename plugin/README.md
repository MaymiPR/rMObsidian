# rMObsidian Plugin

The settings screen for rMObsidian inside Obsidian: choose which vault folders go to the
reMarkable and which reMarkable folders come into the vault, pause everything, and see how the
server is doing.

It makes no network connection. It writes one file in the vault,
`reMarkable/rMObsidian settings.json`, and reads one that the server writes,
`reMarkable/rMObsidian status.json`. Self-hosted LiveSync carries both between this device
and the server, which is [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs) with
this vault connected. The server's web app has the same settings, so the plugin is optional.

## Install, build

[docs/INSTALL.md](../docs/INSTALL.md), Step 4, installs it; [docs/BUILDING.md](../docs/BUILDING.md) builds it from
source.
