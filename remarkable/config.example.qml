// Settings for the rMObsidian switch on the reMarkable. Lives at
//   /home/root/.config/rmobsidian/config.qml
// url:   the rMObsidian Server's address, without a slash at the end
// token: RMOBSIDIAN_API_TOKEN from the server's .env on the server
import QtQuick 2.5

QtObject {
    property string url: "https://rmobsidian.example.com"
    property string token: "paste-the-token-here"
}
