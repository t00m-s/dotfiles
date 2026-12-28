import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
import ".."

PanelWindow {
    id: root
    objectName: "controlsPopup"
    required property var barWindow
    screen: barWindow.screen
    anchors { top: true; right: true }
    margins { top: barWindow.height + Settings.outerMargin; right: Settings.outerMargin }
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand
    implicitWidth: 340
    implicitHeight: Math.min(content.implicitHeight + 36,
                             screen ? screen.height - barWindow.height - 8
                                    : content.implicitHeight + 36)
    color: "transparent"
    visible: false
    readonly property bool connectivityAvailable: SystemState.data.wifiPresent === true
        || SystemState.data.bluetoothPresent === true
    readonly property var audioSinks: SystemState.data.audioSinks || []
    readonly property var powerProfiles: SystemState.data.powerProfiles || []
    readonly property string powerProfile: SystemState.data.powerProfile || ""
    // Destructive session actions ask first; lock and suspend act immediately.
    property string pendingSession: ""
    // Output devices and session actions stay collapsed until asked for.
    property bool audioExpanded: false
    property bool sessionExpanded: false

    readonly property string outputLabel: {
        for (const sink of audioSinks)
            if (sink.default) return sink.description;
        return audioSinks.length > 0 ? audioSinks[0].description : "";
    }
    // Keep the chevron visible: shorten the name before appending it.
    readonly property string outputTriggerLabel: {
        const name = outputLabel.length > 24 ? outputLabel.slice(0, 23) + "…" : outputLabel;
        return name + "   " + (audioExpanded ? "󰅃" : "󰅀");
    }

    function toggleAudio() {
        audioExpanded = !audioExpanded;
        if (audioExpanded) {
            sessionExpanded = false;
            pendingSession = "";
        }
    }

    function toggleSession() {
        sessionExpanded = !sessionExpanded;
        audioExpanded = false;
        if (!sessionExpanded) pendingSession = "";
    }

    function profileLabel(name) {
        return name === "power-saver" ? "Power saver"
            : name.charAt(0).toUpperCase() + name.slice(1);
    }

    function sessionLabel(action) {
        return {
            "session-logout": "Log out",
            "session-restart": "Restart",
            "session-shutdown": "Shut down"
        }[action] || action;
    }

    onVisibleChanged: if (!visible) {
        pendingSession = "";
        audioExpanded = false;
        sessionExpanded = false;
    }

    HyprlandFocusGrab {
        windows: [root, root.barWindow]
        active: root.visible
        onCleared: root.visible = false
    }
    Rectangle {
        anchors.fill: parent
        radius: 20
        topLeftRadius: 0
        topRightRadius: 0
        color: Theme.panel
        border.color: Theme.border
        border.width: 1
        ColumnLayout {
            id: content
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 18 }
            spacing: 18
            RowLayout {
                Layout.fillWidth: true
                Text { text: "Quick controls"; color: Theme.text; font.family: Theme.font; font.pixelSize: 15; font.bold: true; Layout.fillWidth: true }
                Chip { objectName: "closeControls"; icon: "󰅖"; interactive: true; tooltip: "Close"; onClicked: root.visible = false }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    objectName: "appearanceLabel"
                    text: "Appearance · " + (Theme.darkMode ? "Dark" : "Light")
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: 12
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: 6
                    Repeater {
                        model: ["system", "light", "dark"]
                        Chip {
                            required property string modelData
                            objectName: "theme-" + modelData
                            label: modelData.charAt(0).toUpperCase() + modelData.slice(1)
                            icon: modelData === "system" ? "󰌢" : (modelData === "light" ? "󰃠" : "󰖔")
                            background: Theme.mode === modelData ? Theme.hover : Theme.surface
                            accent: Theme.mode === modelData ? Theme.accent : Theme.muted
                            tooltip: modelData === "system" ? "Follow the system light/dark preference automatically" : "Always use " + modelData + " mode"
                            interactive: true
                            onClicked: Theme.setMode(modelData)
                        }
                    }
                }
            }
            ColumnLayout {
                objectName: "powerSection"
                visible: root.powerProfile !== ""
                Layout.fillWidth: true
                spacing: 8
                Text {
                    objectName: "powerProfileLabel"
                    text: "Power profile · " + root.profileLabel(root.powerProfile)
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: 12
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: 6
                    visible: root.powerProfiles.length > 0
                    Repeater {
                        model: root.powerProfiles
                        Chip {
                            required property string modelData
                            objectName: "power-" + modelData
                            label: root.profileLabel(modelData)
                            background: root.powerProfile === modelData ? Theme.hover : Theme.surface
                            tooltip: root.powerProfile === modelData
                                ? "Current power profile"
                                : "Switch to the " + root.profileLabel(modelData) + " profile"
                            interactive: true
                            onClicked: SystemState.control("power-profile-set", modelData)
                        }
                    }
                }
                Text {
                    objectName: "powerProfileHint"
                    visible: root.powerProfiles.length === 0
                    text: "Read-only · install power-profiles-daemon to switch"
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: 11
                    Layout.fillWidth: true
                }
            }
            ControlSlider {
                objectName: "volumeSlider"
                Layout.fillWidth: true
                title: SystemState.data.muted ? "Volume · muted" : "Volume"
                icon: SystemState.data.muted ? "󰝟" : "󰕾"
                available: SystemState.data.volume !== null && SystemState.data.volume !== undefined
                level: SystemState.data.volume || 0
                onMoved: value => SystemState.control("volume-set", Math.round(value))
            }
            ColumnLayout {
                objectName: "audioSection"
                visible: root.audioSinks.length > 1
                Layout.fillWidth: true
                spacing: 6
                Chip {
                    objectName: "audioDeviceTrigger"
                    Layout.fillWidth: true
                    icon: "󰕾"
                    label: root.outputTriggerLabel
                    tooltip: "Output: " + root.outputLabel +
                        (root.audioExpanded
                            ? "\nClick: hide the other output devices"
                            : "\nClick: choose another output device")
                    interactive: true
                    onClicked: root.toggleAudio()
                }
                GridLayout {
                    objectName: "audioDevices"
                    visible: root.audioExpanded
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 6
                    rowSpacing: 6
                    Repeater {
                        model: root.audioSinks
                        Chip {
                            required property var modelData
                            objectName: "audioSink-" + modelData.id
                            Layout.fillWidth: true
                            maxLabelWidth: 118
                            label: modelData.description
                            background: modelData.default ? Theme.hover : Theme.surface
                            tooltip: modelData.description + (modelData.default
                                ? "\nCurrent output device"
                                : "\nClick: play through this output")
                            interactive: !modelData.default
                            onClicked: {
                                SystemState.control("audio-sink-set", modelData.id);
                                root.audioExpanded = false;
                            }
                        }
                    }
                }
            }
            Chip {
                label: SystemState.data.muted ? "Unmute" : "Mute output"
                icon: SystemState.data.muted ? "󰕾" : "󰝟"
                interactive: true
                onClicked: SystemState.control("volume-mute")
            }
            ControlSlider {
                objectName: "brightnessSlider"
                visible: available
                Layout.fillWidth: true
                title: "Brightness"
                icon: "󰃠"
                available: SystemState.data.brightness !== null && SystemState.data.brightness !== undefined
                level: SystemState.data.brightness || 0
                onMoved: value => SystemState.control("brightness-set", Math.max(1, Math.round(value)))
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
            ColumnLayout {
                objectName: "connectivitySection"
                visible: root.connectivityAvailable
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: "Connectivity"
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: 12
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: 6
                    Chip {
                        objectName: "wifiControl"
                        visible: SystemState.data.wifiPresent === true
                        icon: !SystemState.data.wifiEnabled
                            ? "󰤭"
                            : (SystemState.data.wifiConnected ? "󰤨" : "󰤯")
                        label: "Wi-Fi " + (SystemState.data.wifiEnabled ? "on" : "off")
                        accent: !SystemState.data.wifiEnabled
                            ? Theme.muted
                            : (SystemState.data.wifiConnected ? Theme.green : Theme.peach)
                        tooltip: "Wi-Fi " + (SystemState.data.wifiEnabled ? "on" : "off") +
                            (SystemState.data.wifiEnabled && SystemState.data.wifiInterface
                                ? " · " + SystemState.data.wifiInterface : "") +
                            "\nClick: turn Wi-Fi " + (SystemState.data.wifiEnabled ? "off" : "on")
                        interactive: true
                        onClicked: SystemState.control("wifi-toggle")
                    }
                    Chip {
                        objectName: "bluetoothControl"
                        visible: SystemState.data.bluetoothPresent === true
                        icon: SystemState.data.bluetoothEnabled ? "󰂯" : "󰂲"
                        label: "Bluetooth " + (SystemState.data.bluetoothEnabled ? "on" : "off")
                        accent: SystemState.data.bluetoothEnabled ? Theme.accent : Theme.muted
                        tooltip: "Bluetooth " + (SystemState.data.bluetoothEnabled ? "on" : "off") +
                            (SystemState.data.bluetoothConnected
                                ? " · " + SystemState.data.bluetoothConnected + " connected" : "") +
                            "\nClick: turn Bluetooth " + (SystemState.data.bluetoothEnabled ? "off" : "on")
                        interactive: true
                        onClicked: SystemState.control("bluetooth-toggle")
                    }
                    Chip {
                        objectName: "airplaneControl"
                        visible: SystemState.data.airplaneActive !== undefined
                        icon: "󰀝"
                        accent: SystemState.data.airplaneActive ? Theme.accent : Theme.muted
                        background: SystemState.data.airplaneActive ? Theme.hover : Theme.surface
                        tooltip: "Airplane mode " +
                            (SystemState.data.airplaneActive
                                ? "on · Wi-Fi and Bluetooth are off"
                                : "off") +
                            "\nClick: turn every radio " +
                            (SystemState.data.airplaneActive ? "back on" : "off")
                        interactive: true
                        onClicked: SystemState.control("airplane-toggle")
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                height: 1
                color: Theme.border
                visible: root.connectivityAvailable
            }
            ColumnLayout {
                objectName: "sessionSection"
                Layout.fillWidth: true
                spacing: 6
                Chip {
                    objectName: "sessionTrigger"
                    Layout.fillWidth: true
                    label: "Session   " + (root.sessionExpanded ? "󰅃" : "󰅀")
                    tooltip: root.sessionExpanded
                        ? "Click: hide the session actions"
                        : "Lock, suspend, log out, restart or shut down"
                    interactive: true
                    onClicked: root.toggleSession()
                }
                GridLayout {
                    objectName: "sessionActions"
                    visible: root.sessionExpanded && root.pendingSession === ""
                    Layout.fillWidth: true
                    columns: 3
                    columnSpacing: 6
                    rowSpacing: 6
                    Chip {
                        objectName: "sessionLock"
                        label: "Lock"
                        tooltip: "Lock the screen now"
                        interactive: true
                        onClicked: {
                            SystemState.control("session-lock");
                            root.sessionExpanded = false;
                        }
                    }
                    Chip {
                        objectName: "sessionSuspend"
                        label: "Suspend"
                        tooltip: "Suspend the system"
                        interactive: true
                        onClicked: {
                            SystemState.control("session-suspend");
                            root.sessionExpanded = false;
                        }
                    }
                    Chip {
                        objectName: "sessionLogout"
                        label: "Log out"
                        tooltip: "Leave Hyprland and return to the display manager"
                        interactive: true
                        onClicked: root.pendingSession = "session-logout"
                    }
                    Chip {
                        objectName: "sessionRestart"
                        label: "Restart"
                        tooltip: "Restart the machine"
                        interactive: true
                        onClicked: root.pendingSession = "session-restart"
                    }
                    Chip {
                        objectName: "sessionShutdown"
                        label: "Shut down"
                        tooltip: "Power the machine off"
                        interactive: true
                        onClicked: root.pendingSession = "session-shutdown"
                    }
                }
                RowLayout {
                    objectName: "sessionConfirm"
                    visible: root.sessionExpanded && root.pendingSession !== ""
                    Layout.fillWidth: true
                    spacing: 6
                    Text {
                        objectName: "sessionConfirmLabel"
                        text: root.sessionLabel(root.pendingSession) + "?"
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: 12
                        Layout.fillWidth: true
                    }
                    Chip {
                        objectName: "sessionCancel"
                        label: "Cancel"
                        interactive: true
                        onClicked: root.pendingSession = ""
                    }
                    Chip {
                        objectName: "sessionConfirmYes"
                        label: root.sessionLabel(root.pendingSession)
                        background: Theme.hover
                        interactive: true
                        onClicked: {
                            SystemState.control(root.pendingSession);
                            root.pendingSession = "";
                            root.sessionExpanded = false;
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: (SystemState.data.networkOnline ? "Connected · " : "Offline · ") + (SystemState.data.networkInterface || "No default route")
                    color: SystemState.data.networkOnline ? Theme.green : Theme.muted
                    font.family: Theme.font; font.pixelSize: 12
                    Layout.fillWidth: true; elide: Text.ElideRight
                }
                Text { text: SystemState.data.networkAddress || "No IP address"; color: Theme.muted; font.family: Theme.font; font.pixelSize: 12 }
                Text {
                    text: "↓ " + SystemState.rate(SystemState.data.networkRx) + "    ↑ " + SystemState.rate(SystemState.data.networkTx)
                    color: Theme.text; font.family: Theme.font; font.pixelSize: 12
                }
            }
            Text {
                visible: SystemState.error !== ""
                text: SystemState.error
                color: Theme.red
                font.family: Theme.font; font.pixelSize: 11
                Layout.fillWidth: true; wrapMode: Text.WordWrap
            }
        }
    }
}
