# Security

rMObsidian's reMarkable part asks the server ([rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs)) to switch or
archive a document, with a token kept in a file on the reMarkable. Its plugin writes a settings file in the vault that
the server follows. A way to make the reMarkable part or the plugin run something from the content of a note, a
notebook or a server's answer, to make them send the token anywhere but the server named in the settings file, or to
make the plugin change files outside the vault's `reMarkable` folder, is a security bug here. A fault in what the
server does with a request is reported to
[rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/SECURITY.md).

Please report one privately with GitHub's **Report a vulnerability** button (Security tab > Advisories), not in a
public issue. Include the part and its version, the reMarkable's software version, and the steps that trigger it. Leave
out your own host names, addresses and tokens.

Fixes go into the next release; only the latest release is supported.

After a report: an answer within 7 days, and a fix or a plan within 30. A fix is released before its details are
made public; the advisory then names the fixed version and credits the reporter, if they want that. How a fix is
made is in [CONTRIBUTING.md](https://github.com/MaymiPR/rmfakecloud-rs/blob/main/CONTRIBUTING.md#security-fixes).

Every release lists its files in `SHA256SUMS.txt` and carries GitHub build provenance attestations
(`gh attestation verify <file> --repo MaymiPR/rMObsidian`). No other download location is the project's. The image
`ghcr.io/maymipr/rmobsidian` of the retired rMObsidian Server gets no fixes.

The token in `config.qml` is a secret: the file is readable by the reMarkable's own user only, and is never attached
to an issue.
