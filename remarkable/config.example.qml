// Settings for the rmObsidian entries in the reMarkable's More menu. Lives at
//   /home/root/.config/rmobsidian/config.qml
// The server makes this file with the token in it: in rmfakecloud-rs's web app, Integrations, Obsidian,
// Switching on the reMarkable, Download config.qml. By hand:
// url:   the server's address followed by /obsidian, without a slash at the end
// token: the token that page made; only the newest one works
// Optional:
// vaultAddress: the address the server takes mail for the vault at (its setting RM_VAULT_EMAIL). With it, More shows
//               "Send to vault as PDF" and "Send to vault as PNG". Empty, or without the line, neither is there.
import QtQuick 2.5

QtObject {
    property string url: "https://cloud.example.com/obsidian"
    property string token: "paste-the-token-here"
    property string vaultAddress: ""
}
