# rMObsidian Plugin

The settings screen for rMObsidian inside Obsidian: choose which vault folders go to the
reMarkable and which reMarkable folders come into the vault, pause everything, and see how the
server is doing.

It makes no network connection. It writes one file in the vault,
`reMarkable/rMObsidian settings.json`, and reads one that rMObsidian Server writes,
`reMarkable/rMObsidian status.json`. Your sync (for example Self-hosted LiveSync) carries
both between this device and the server.

## Install, build

[docs/INSTALL.md](../docs/INSTALL.md), Step 6, installs it; [docs/BUILDING.md](../docs/BUILDING.md) builds it from
source.
