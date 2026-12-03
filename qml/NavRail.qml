pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Card {
    id: root
    property var model: []
    property int current: 0
    signal picked(int index)

    implicitWidth: 92
    shapeRadius: Theme.xl

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 20
        anchors.bottomMargin: 20
        spacing: 6

        Logo {
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: 18
            Layout.preferredWidth: size
            Layout.preferredHeight: size
            size: 36
        }

        Repeater {
            model: root.model

            Item {
                id: item
                required property var modelData
                required property int index
                readonly property bool on: index === root.current
                Layout.fillWidth: true
                Layout.preferredHeight: 68
                Accessible.role: Accessible.PageTab
                Accessible.name: modelData.label
                Accessible.selected: on

                Rectangle {
                    id: pill
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 4
                    height: 32
                    width: item.on ? 56 : 32
                    radius: 16
                    color: item.on ? Theme.secondaryContainer : "transparent"
                    SpringBehavior on width { preset: Motion.spatialFast; eps: 0.2 }
                    ColorBehavior on color {}

                    Rectangle {
                        anchors.centerIn: parent
                        width: 22
                        height: 22
                        radius: 11
                        color: item.index < root.current ? Theme.surfaceOn : "transparent"
                        border.width: item.index < root.current ? 0 : 1.5
                        border.color: item.on ? Theme.secondaryContainerOn : Theme.surfaceVariantOn
                        ColorBehavior on color {}

                        Icon {
                            anchors.centerIn: parent
                            visible: item.index < root.current
                            name: "check"
                            size: 16
                            tint: Theme.surface
                        }

                        Txt {
                            anchors.centerIn: parent
                            visible: item.index >= root.current
                            role: "labelS"
                            text: item.index + 1
                            color: item.on ? Theme.secondaryContainerOn : Theme.surfaceVariantOn
                        }
                    }
                }

                Txt {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 40
                    role: "labelM"
                    emphasized: item.on
                    text: item.modelData.label
                    color: item.on ? Theme.surfaceOn : Theme.surfaceVariantOn
                }

                TapHandler {
                    enabled: item.modelData.enabled
                    onTapped: root.picked(item.index)
                }
            }
        }

        Item {
            Layout.fillHeight: true
        }
    }
}
