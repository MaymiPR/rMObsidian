// Settings for the rMObsidian entries in the reMarkable's More menu. Lives at
//   /home/root/.config/rmobsidian/config.qml
// The server makes this file with the token in it: in rmfakecloud-rs's web app, Integrations, Obsidian,
// Switching on the reMarkable, Download config.qml. By hand:
// url:   the server's address followed by /obsidian, without a slash at the end
// token: the token that page made; only the newest one works
// Optional:
// vaultAddress:  the address the server takes mail for the vault at (its setting RM_VAULT_EMAIL). With it, More shows
//                "Send to vault". Empty, or without the line, there is no such entry.
// everyDocument: true shows "Edit as notebook" and "Back to PDF" on a PDF or notebook outside the "Obsidian" folder
//                too. Leave it false until the server can switch such a document: until then it answers
//                "Not a note sent from Obsidian".
import QtQuick 2.5

QtObject {
    property string url: "https://cloud.example.com/obsidian"
    property string token: "paste-the-token-here"
    property string vaultAddress: ""
    property bool everyDocument: false
}
