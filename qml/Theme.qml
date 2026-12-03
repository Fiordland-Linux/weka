pragma Singleton
import QtQuick

QtObject {
    id: root

    property bool dark: true
    property bool lowEnd: false
    property bool symbols: true

    readonly property color primary: dark ? "#D3D6DB" : "#3B4047"
    readonly property color primaryOn: dark ? "#1B1D20" : "#FFFFFF"
    readonly property color primaryContainer: dark ? "#3A3E44" : "#DDE0E5"
    readonly property color primaryContainerOn: dark ? "#EDEEF0" : "#1B1D20"
    readonly property color secondary: dark ? "#B6BAC0" : "#585C62"
    readonly property color secondaryContainer: dark ? "#33373C" : "#E1E3E7"
    readonly property color secondaryContainerOn: dark ? "#E1E3E6" : "#1B1D20"
    readonly property color tertiary: dark ? "#B6BAC0" : "#585C62"
    readonly property color tertiaryOn: dark ? "#1B1D20" : "#FFFFFF"
    readonly property color tertiaryContainer: dark ? "#3A3E44" : "#DDE0E5"
    readonly property color tertiaryContainerOn: dark ? "#E1E3E6" : "#1B1D20"
    readonly property color error: dark ? "#FFB4AB" : "#BA1A1A"
    readonly property color errorOn: dark ? "#690005" : "#FFFFFF"
    readonly property color errorContainer: dark ? "#93000A" : "#FFDAD6"
    readonly property color errorContainerOn: dark ? "#FFDAD6" : "#410002"
    readonly property color surface: dark ? "#1B1C1E" : "#F5F5F6"
    readonly property color surfaceDim: dark ? "#1B1C1E" : "#D9DADC"
    readonly property color surfaceBright: dark ? "#3A3C40" : "#F5F5F6"
    readonly property color surfaceContainerLowest: dark ? "#151617" : "#FFFFFF"
    readonly property color surfaceContainerLow: dark ? "#1F2022" : "#F0F0F2"
    readonly property color surfaceContainer: dark ? "#242527" : "#EAEAEC"
    readonly property color surfaceContainerHigh: dark ? "#2D2E31" : "#E4E4E6"
    readonly property color surfaceContainerHighest: dark ? "#37383C" : "#DEDEE0"
    readonly property color surfaceOn: dark ? "#E6E7E9" : "#1B1C1E"
    readonly property color surfaceVariantOn: dark ? "#B0B3B9" : "#47494E"
    readonly property color outline: dark ? "#878A90" : "#76787D"
    readonly property color outlineVariant: dark ? "#45474B" : "#C4C6CA"
    readonly property color inverseSurface: dark ? "#E6E7E9" : "#2F3032"
    readonly property color inverseOnSurface: dark ? "#2F3032" : "#F0F0F2"
    readonly property color wallTop: dark ? "#161718" : "#E4E4E6"
    readonly property color wallBottom: dark ? "#0B0C0D" : "#F5F5F6"

    readonly property real glassAlpha: lowEnd ? 0.94 : 0.72

    readonly property int none: 0
    readonly property int xs: 4
    readonly property int sm: 8
    readonly property int md: 12
    readonly property int lg: 16
    readonly property int lgInc: 20
    readonly property int xl: 28
    readonly property int xlInc: 32
    readonly property int xxl: 48

    readonly property string font: "Inter"
    readonly property string mono: "JetBrains Mono"
    readonly property string symbolFont: "Material Symbols Rounded"

    readonly property var type: ({
        displayL: { s: 57, l: 64, w: 400, tight: true },
        displayM: { s: 45, l: 52, w: 400, tight: true },
        displayS: { s: 36, l: 44, w: 400, tight: true },
        headlineL: { s: 32, l: 40, w: 500, tight: true },
        headlineM: { s: 28, l: 36, w: 500, tight: true },
        headlineS: { s: 24, l: 32, w: 500, tight: true },
        titleL: { s: 22, l: 28, w: 600, tight: false },
        titleM: { s: 16, l: 24, w: 600, tight: false },
        titleS: { s: 14, l: 20, w: 600, tight: false },
        bodyL: { s: 16, l: 24, w: 500, tight: false },
        bodyM: { s: 14, l: 20, w: 500, tight: false },
        bodyS: { s: 12, l: 16, w: 500, tight: false },
        labelL: { s: 14, l: 20, w: 600, tight: false },
        labelM: { s: 12, l: 16, w: 600, tight: false },
        labelS: { s: 11, l: 16, w: 600, tight: false },
        mono: { s: 12, l: 18, w: 400, tight: false }
    })

    function glass(c) {
        return Qt.alpha(c, glassAlpha)
    }
}
