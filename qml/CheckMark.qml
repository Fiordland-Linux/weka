import QtQuick

Rectangle {
    id: check

    property bool checked: false

    implicitWidth: 22
    implicitHeight: 22
    radius: checked ? 7 : 5
    color: checked ? Theme.primary : "transparent"
    border.width: checked ? 0 : 2
    border.color: Theme.surfaceVariantOn
    SpringBehavior on radius { preset: Motion.spatialFast; eps: 0.05 }
    ColorBehavior on color {}

    Icon {
        anchors.centerIn: parent
        name: "check"
        size: 18
        tint: Theme.primaryOn
        scale: check.checked ? 1 : 0.4
        opacity: check.checked ? 1 : 0
        SpringBehavior on scale { preset: Motion.spatialFast; eps: 0.01 }
    }
}
