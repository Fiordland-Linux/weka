import QtQuick

Item {
    id: root

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.dark ? "#161718" : Theme.wallTop }
            GradientStop { position: 0.55; color: Theme.dark ? "#131415" : Theme.wallTop }
            GradientStop { position: 1.0; color: Theme.wallBottom }
        }
    }

    Rectangle {
        width: parent.width * 1.2
        height: width
        x: parent.width * 0.35
        y: parent.height * 0.25
        radius: width / 2
        color: Qt.alpha(Theme.tertiary, 0.06)
    }
}
