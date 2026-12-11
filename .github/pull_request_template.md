## What and why

<!-- What changes for a user, and why. Name the part: Server, reMarkable, Plugin. -->

## How it was checked

<!-- The local check, the tests added, and what ran on a device: the reMarkable's software version and what was done
     there. A change to what a user sees or to what is removed needs a run on a device. -->

- [ ] `bash scripts/check.sh` passes
- [ ] A change to what the server does with a note or a page has a test in `server/tests/`
- [ ] A user-facing change has a line in `CHANGELOG.md` under `## Unreleased`
- [ ] Nothing private is in the change: no host name, address, token or device id of a real installation
