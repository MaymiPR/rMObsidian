# Security

rMObsidian Server holds a login to the cloud replacement the reMarkable syncs with, reads and writes a copy of the
vault, and answers requests from the reMarkable on its API with a token. A way to make it read, change or remove
something outside what its settings name, to reach the API without the token, or to make the server, the plugin or
the reMarkable part run something from the content of a note or a notebook, is a security bug.

Please report one privately with GitHub's **Report a vulnerability** button (Security tab > Advisories), not in a
public issue. Include the part and its version, the reMarkable's software version, and the steps that trigger it. Leave
out your own host names, addresses and tokens.

Fixes go into the next release; only the latest release is supported.

Every release lists its files in `SHA256SUMS.txt` and carries GitHub build provenance attestations
(`gh attestation verify <file> --repo MaymiPR/rMObsidian`). The image is `ghcr.io/maymipr/rmobsidian`; no other
image and no other download location is the project's.

The token in `.env` and the login in `rmapi.conf` are secrets: both files are readable by their owner only, and
neither is ever attached to an issue.
