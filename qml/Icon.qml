import QtQuick

Text {
    id: root
    property string name
    property bool filled: false
    property real size: 24
    property real fill: filled ? 1 : 0
    property color tint: Theme.surfaceOn

    readonly property var glyphs: ({
        check: [0xE5CA, "✓"],
        close: [0xE5CD, "×"],
        error: [0xF8B6, "!"],
        expand_more: [0xE5CF, "⌵"],
        lock: [0xE899, "■"]
    })
    readonly property var entry: glyphs[name] || [0xE5CD, "?"]
    readonly property bool shown: ["check", "close", "expand_more", "error", "lock"].indexOf(name) >= 0

    text: !shown ? "" : Theme.symbols ? String.fromCodePoint(entry[0]) : entry[1]
    color: tint
    font.family: Theme.symbols ? Theme.symbolFont : Theme.font
    font.pixelSize: size
    font.variableAxes: ({ "FILL": fill, "wght": 400, "GRAD": 0, "opsz": 24 })
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    width: shown ? size : 0
    height: shown ? size : 0
    visible: shown
    Accessible.ignored: true

    FadeBehavior on fill {}
}
