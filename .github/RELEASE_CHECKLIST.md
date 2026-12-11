Release checklist for rMObsidian. One list for every release: tick each item as it happens and close this issue
when the release is live. The flow in short is in CONTRIBUTING.md under "Making a release"; the rules are in
STANDARDS.md.

## Before the version bump

- [ ] The local check passes with zero warnings, with the image: `bash scripts/check.sh --image`; on a public
  repository Lint and CI are green on `main` (`gh run list --branch main --limit 5`).
- [ ] Every part of this version has run on a device, installed by the steps of `docs/INSTALL.md`: the server from
  its image, the plugin, the reMarkable file. The reMarkable's software version is in the README's compatibility table.
- [ ] Run on the device since the last change to it: a notebook into the vault, a page note's text back to the
  reMarkable, a note to the reMarkable and its ink back, the switch to a notebook and back, a conflict under "always ask"
  and under "join", a removal into each trash and its restore.
- [ ] `CHANGELOG.md` has everything user-facing under `## Unreleased`, each line naming its part.
- [ ] `docs/INSTALL.md` matches the files of this version: the compose example, the env example, the settings table.
- [ ] The release gate passes: `python scripts/check_repo.py --release` (nothing private, no attribution form, no
  dash, one version in every part, `## Unreleased` first in the CHANGELOG, the hero screenshot, the icon and the
  social preview present).
- [ ] `.provenance` names every file with an origin outside the repository; the README's License section names
  every dependency the image holds.
- [ ] The frozen identity in CONTRIBUTING.md is unchanged, or the CHANGELOG states the migration.

## The bump and the tag

- [ ] `python scripts/bump_version.py <version> --dry`, then without `--dry`: every part and CHANGELOG.md updated,
  commit `Release <version>`, `main` pushed.
- [ ] A first release, or the workflows changed since the last one: Build and release run by hand on `main`
  (artifacts only) and its files checked.
- [ ] Approval for the tag recorded with its date.
- [ ] `python scripts/bump_version.py <version> --tag`, then `git push origin <version>`; or Build and release run by
  hand with the version typed in (a `-rc.N` version first for a pre-release).
- [ ] The release run is green on every job with zero warnings.

## After

- [ ] The release page is not a draft; its title is the version; it holds `main.js`, `manifest.json`, `styles.css`,
  `rmobsidian-3.29.qmd`, `SHA256SUMS.txt` and `VERSIONS.txt`; the notes are the CHANGELOG section plus the footer.
- [ ] `docker pull ghcr.io/maymipr/rmobsidian:<version>` works on amd64 and on arm64, and `latest` is this version.
  First release only: the package is set to public.
- [ ] BRAT installs the plugin from the release on a desktop and on a phone.
- [ ] One file downloaded on another machine; its digest equals its line in `SHA256SUMS.txt`;
  `gh attestation verify <file> --repo MaymiPR/rMObsidian` passes.
- [ ] The README's badges show the new version.
- [ ] First release only: the social preview uploaded and the repository settings applied (description, topics,
  squash merge, delete head branches on merge, rulesets protecting main and the release tags, secret scanning,
  private vulnerability reporting, GitHub-owned actions only).
- [ ] This issue closed.
