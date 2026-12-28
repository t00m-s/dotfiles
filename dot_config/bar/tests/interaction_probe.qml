import QtQuick
import QtTest
import Quickshell
import Quickshell.Hyprland
import "."
import "components"

ShellRoot {
    id: root
    property var app
    function locate(item, name) {
        if (item.objectName === name) return item;
        for (let i = 0; i < item.children.length; i++) {
            const found = locate(item.children[i], name);
            if (found) return found;
        }
        return null;
    }
    PanelWindow {
        anchors { top: true; left: true; right: true }
        implicitHeight: 1
        TestCase {
            name: "BarInteraction"
            when: true
            // Animations and layer-shell mapping are asynchronous: wait for the
            // state instead of assuming a fixed delay is enough.
            function waitFor(check, message, timeout) {
                const deadline = Date.now() + (timeout || 2000);
                while (!check()) {
                    if (Date.now() > deadline) fail(message);
                    wait(20);
                }
            }
            function dragSlider(popup, name, action, field) {
                const control = root.locate(popup.contentItem, name);
                const input = root.locate(control, "sliderInput");
                verify(input.enabled, "Slider is disabled");
                verify(input.height >= 32, "Slider hit area is too small");
                verify(input.handle.implicitWidth > 0 && input.handle.implicitHeight > 0);
                compare(input.background.height, 6);
                compare(input.handle.width, 16);
                compare(input.handle.height, 16);
                const expectedX = input.leftPadding + input.visualPosition * (input.availableWidth - input.handle.width);
                waitFor(() => Math.abs(input.handle.x - expectedX) < 0.01,
                        "Thumb position does not match its value");
                const x = input.leftPadding + input.position * (input.availableWidth - input.handle.width) + input.handle.width / 2;
                const y = input.height / 2;
                const previousCommands = SystemState.controlCount;
                mousePress(input, x, y);
                mouseMove(input, input.width * 0.45, y, 30);
                // News of the drag must arrive while the button is still down,
                // but how quickly depends on the machine: wait for it.
                waitFor(() => SystemState.controlCount > previousCommands,
                        "Hardware updates waited until release");
                mouseMove(input, input.width * 0.8, y, 30);
                wait(70);
                compare(SystemState.lastValue, Math.round(control.displayedLevel));
                verify(input.pressed);
                verify(control.displayedLevel > 70, "Dragging did not move the thumb");
                const draggedValue = control.displayedLevel;
                // A stale polling update must not interrupt a gesture.
                const update = Object.assign({}, SystemState.data);
                update[field] = 10;
                SystemState.data = update;
                compare(control.displayedLevel, draggedValue);
                mouseRelease(input, input.width * 0.8, y);
                compare(SystemState.lastAction, action);
                compare(SystemState.lastValue, Math.round(draggedValue));
                compare(control.displayedLevel, draggedValue);
                wait(100);
                compare(control.displayedLevel, draggedValue);
                // Clicking away from the thumb must work across the whole track.
                mouseClick(input, input.width * 0.2, y);
                verify(control.displayedLevel < 30, "Track click did not move the thumb");
                compare(SystemState.lastAction, action);
                compare(SystemState.lastValue, Math.round(control.displayedLevel));
                const confirmed = Object.assign({}, SystemState.data);
                confirmed[field] = 42;
                SystemState.data = confirmed;
                waitFor(() => Math.abs(control.displayedLevel - 42) < 0.01,
                        "Confirmed value did not replace the dragged thumb");
            }
            function test_controls() {
                try {
                    // These clicks would act for real without the mock.
                    verify(SystemState.lastAction !== undefined,
                           "interaction_probe requires tests/MockSystemState.qml");
                    const component = Qt.createComponent("app.qml");
                    if (component.status === Component.Error) console.error("APP_LOAD_ERROR", component.errorString());
                    tryCompare(component, "status", Component.Ready, 3000);
                    root.app = component.createObject(root);
                    verify(root.app !== null, component.errorString());
                    wait(300);
                    const bar = root.app.barWindows[0];
                    const left = root.locate(bar.contentItem, "leftGroup");
                    const right = root.locate(bar.contentItem, "rightGroup");
                    const center = root.locate(bar.contentItem, "centerGroup");
                    compare(left.x, 0);
                    compare(right.x + right.width, bar.width);
                    verify(Math.abs(center.x + center.width / 2 - bar.width / 2) <= 0.5, "Center group is not centered");
                    verify(left.leftEdge && !right.leftEdge, "Edge groups are facing the wrong way");
                    // Every existing workspace owns a click target on the bar.
                    const workspaceIds = Hyprland.workspaces.values
                        .filter(ws => !ws.name.startsWith("special:"))
                        .map(ws => ws.id);
                    verify(workspaceIds.length > 0, "No workspace to switch to");
                    for (const id of workspaceIds)
                        verify(root.locate(bar.contentItem, "workspace-" + id) !== null,
                               "Workspace pill " + id + " has no click target");
                    // Hyprland 0.57 evaluates dispatchers as Lua while older
                    // releases need the legacy text; both come from the probe.
                    const luaDispatch = HyprDispatch.luaSupported;
                    HyprDispatch.luaSupported = true;
                    compare(HyprDispatch.workspaceRequest(3), 'hl.dsp.focus({ workspace = "3" })');
                    compare(HyprDispatch.monitorRequest("eDP-1"), 'hl.dsp.focus({ monitor = "eDP-1" })');
                    HyprDispatch.luaSupported = false;
                    compare(HyprDispatch.workspaceRequest(3), "workspace 3");
                    compare(HyprDispatch.workspaceRequest("e+1"), "workspace e+1");
                    compare(HyprDispatch.monitorRequest("eDP-1"), "focusmonitor eDP-1");
                    HyprDispatch.luaSupported = luaDispatch;
                    const chip = root.locate(bar.contentItem, "networkControl");
                    const popup = bar.controlsWindow;
                    verify(chip.width > 0 && chip.height > 0);
                    mouseClick(chip, chip.width / 2, chip.height / 2);
                    waitFor(() => popup.visible, "Click did not open controls");
                    const dark = root.locate(popup.contentItem, "theme-dark");
                    verify(dark.width > 0 && dark.height > 0);
                    mouseClick(dark, dark.width / 2, dark.height / 2);
                    compare(Theme.mode, "dark");
                    verify(Theme.darkMode);
                    compare(root.locate(popup.contentItem, "appearanceLabel").text, "Appearance · Dark");
                    const light = root.locate(popup.contentItem, "theme-light");
                    mouseClick(light, light.width / 2, light.height / 2);
                    compare(Theme.mode, "light");
                    verify(!Theme.darkMode);
                    compare(root.locate(popup.contentItem, "appearanceLabel").text, "Appearance · Light");
                    Theme.setMode("system");
                    compare(root.locate(popup.contentItem, "appearanceLabel").text, "Appearance · " + (Theme.darkMode ? "Dark" : "Light"));
                    Settings.pollSeconds = 0; // Shorten telemetry settling in this isolated test.
                    SystemState.data = Object.assign({}, SystemState.data, {volume: 0, brightness: 100});
                    wait(300); // Allow idle telemetry animations to finish.
                    dragSlider(popup, "volumeSlider", "volume-set", "volume");
                    dragSlider(popup, "brightnessSlider", "brightness-set", "brightness");
                    const close = root.locate(popup.contentItem, "closeControls");
                    mouseClick(close, close.width / 2, close.height / 2);
                    verify(!popup.visible, "Close button did not dismiss controls");
                    const dateChip = root.locate(bar.contentItem, "dateControl");
                    const calendarChip = dateChip.visible ? dateChip : root.locate(bar.contentItem, "timeControl");
                    const calendar = bar.calendarWindow;
                    mouseClick(calendarChip, calendarChip.width / 2, calendarChip.height / 2);
                    waitFor(() => calendar.visible, "Date click did not open calendar");
                    verify(!popup.visible);
                    const leapDays = calendar.monthCells(2024, 1);
                    compare(leapDays.length, 42);
                    compare(leapDays[0].getDay(), 1);
                    compare(leapDays.filter(date => date.getMonth() === 1).length, 29);
                    calendar.displayedMonth = new Date(2024, 11, 1, 12);
                    const next = root.locate(calendar.contentItem, "calendarNext");
                    mouseClick(next, next.width / 2, next.height / 2);
                    compare(calendar.displayedMonth.getFullYear(), 2025);
                    compare(calendar.displayedMonth.getMonth(), 0);
                    const previous = root.locate(calendar.contentItem, "calendarPrevious");
                    mouseClick(previous, previous.width / 2, previous.height / 2);
                    compare(calendar.displayedMonth.getFullYear(), 2024);
                    compare(calendar.displayedMonth.getMonth(), 11);
                    calendar.displayedMonth = new Date(2024, 1, 1, 12);
                    wait(50);
                    const leapDay = root.locate(calendar.contentItem, "calendarDay-2024-02-29");
                    mouseClick(leapDay, leapDay.width / 2, leapDay.height / 2);
                    compare(calendar.selectedDate.getDate(), 29);
                    compare(calendar.selectedDate.getMonth(), 1);
                    const today = root.locate(calendar.contentItem, "calendarToday");
                    mouseClick(today, today.width / 2, today.height / 2);
                    verify(calendar.sameDay(calendar.selectedDate, calendar.today));
                    compare(calendar.displayedMonth.getMonth(), calendar.today.getMonth());
                    const calendarClose = root.locate(calendar.contentItem, "closeCalendar");
                    mouseClick(calendarClose, calendarClose.width / 2, calendarClose.height / 2);
                    verify(!calendar.visible);
                    mouseClick(calendarChip, calendarChip.width / 2, calendarChip.height / 2);
                    waitFor(() => calendar.visible, "Reopening the calendar did not work");
                    mouseClick(chip, chip.width / 2, chip.height / 2);
                    waitFor(() => popup.visible, "Click did not open controls");
                    verify(!calendar.visible, "Controls and calendar did not dismiss each other");
                    mouseClick(close, close.width / 2, close.height / 2);
                    verify(!Settings.hoverEnabled, "Hover is not disabled by default");
                    compare(Settings.outerMargin, 0);
                    // Caffeine chip: coffee while awake, sleep icon otherwise.
                    const caffeine = root.locate(bar.contentItem, "caffeineControl");
                    verify(caffeine.width > 0 && caffeine.height > 0, "Caffeine chip is missing");
                    const sleepingIcon = caffeine.icon;
                    verify(sleepingIcon.length > 0, "Caffeine chip has no icon");
                    compare(caffeine.accent.toString(), Theme.muted.toString());
                    mouseClick(caffeine, caffeine.width / 2, caffeine.height / 2);
                    compare(SystemState.lastAction, "caffeine-toggle");
                    SystemState.data = Object.assign({}, SystemState.data, {caffeineActive: true});
                    wait(60);
                    verify(caffeine.icon !== sleepingIcon, "Caffeine icon does not follow its state");
                    compare(caffeine.accent.toString(), Theme.peach.toString());
                    SystemState.data = Object.assign({}, SystemState.data, {caffeineActive: false});
                    wait(60);
                    compare(caffeine.icon, sleepingIcon);
                    // Connectivity toggles live in the popup and stay open when
                    // used, so several quick controls can be flipped in a row.
                    mouseClick(chip, chip.width / 2, chip.height / 2);
                    waitFor(() => popup.visible, "Click did not reopen controls");
                    SystemState.data = Object.assign({}, SystemState.data, {
                        wifiPresent: true, wifiEnabled: true, wifiConnected: true, wifiInterface: "wlan0",
                        bluetoothPresent: true, bluetoothEnabled: false, bluetoothConnected: 1
                    });
                    const wifi = root.locate(popup.contentItem, "wifiControl");
                    const bluetooth = root.locate(popup.contentItem, "bluetoothControl");
                    // Layout positions settle one frame after a section appears.
                    waitFor(() => wifi.visible && bluetooth.visible
                                   && wifi.width > 0 && wifi.x !== bluetooth.x,
                            "Connectivity toggles were not laid out");
                    compare(wifi.accent.toString(), Theme.green.toString());
                    mouseClick(wifi, wifi.width / 2, wifi.height / 2);
                    compare(SystemState.lastAction, "wifi-toggle");
                    verify(popup.visible, "The Wi-Fi toggle closed the popup");
                    verify(bluetooth.label.indexOf("off") !== -1, "Bluetooth toggle ignores its state");
                    mouseClick(bluetooth, bluetooth.width / 2, bluetooth.height / 2);
                    compare(SystemState.lastAction, "bluetooth-toggle");
                    verify(popup.visible, "The Bluetooth toggle closed the popup");
                    // Airplane mode drives both radios from one switch.
                    const airplane = root.locate(popup.contentItem, "airplaneControl");
                    waitFor(() => airplane.visible && airplane.width > 0,
                            "Airplane switch is missing");
                    mouseClick(airplane, airplane.width / 2, airplane.height / 2);
                    compare(SystemState.lastAction, "airplane-toggle");
                    // Without an adapter the controls are absent, not broken.
                    SystemState.data = Object.assign({}, SystemState.data,
                                                     {wifiPresent: false, bluetoothPresent: false});
                    waitFor(() => !wifi.visible && !bluetooth.visible,
                            "Unavailable controls are still shown");
                    // Power profiles switch through the same queue as the sliders.
                    const performance = root.locate(popup.contentItem, "power-performance");
                    waitFor(() => performance.visible && performance.width > 0,
                            "Power profile chips are missing");
                    compare(root.locate(popup.contentItem, "powerProfileLabel").text,
                            "Power profile · Balanced");
                    mouseClick(performance, performance.width / 2, performance.height / 2);
                    compare(SystemState.lastAction, "power-profile-set");
                    compare(SystemState.lastText, "performance");
                    // Output devices stay collapsed behind the current one.
                    SystemState.data = Object.assign({}, SystemState.data, {audioSinks: [
                        {id: 84, name: "alsa_output.speaker", description: "Speaker", default: true},
                        {id: 145, name: "bluez_output.airpods", description: "AirPods", default: false}
                    ]});
                    const audioTrigger = root.locate(popup.contentItem, "audioDeviceTrigger");
                    const speaker = root.locate(popup.contentItem, "audioSink-84");
                    const airpods = root.locate(popup.contentItem, "audioSink-145");
                    waitFor(() => audioTrigger.visible && audioTrigger.width > 0,
                            "Output device row is missing");
                    compare(audioTrigger.label.indexOf("Speaker"), 0);
                    verify(!speaker.visible && !airpods.visible,
                           "Output devices are expanded by default");
                    mouseClick(audioTrigger, audioTrigger.width / 2, audioTrigger.height / 2);
                    waitFor(() => speaker.visible && airpods.visible && speaker.x !== airpods.x,
                            "The output device list did not open");
                    verify(!speaker.interactive, "The current output device is clickable");
                    verify(airpods.interactive, "Other output devices must be clickable");
                    mouseClick(airpods, airpods.width / 2, airpods.height / 2);
                    compare(SystemState.lastAction, "audio-sink-set");
                    compare(SystemState.lastText, "145");
                    waitFor(() => !airpods.visible, "The output device list stayed open");
                    // Session actions likewise live behind one row; destructive
                    // ones ask before they run.
                    const sessionTrigger = root.locate(popup.contentItem, "sessionTrigger");
                    const lock = root.locate(popup.contentItem, "sessionLock");
                    const logout = root.locate(popup.contentItem, "sessionLogout");
                    const shutdown = root.locate(popup.contentItem, "sessionShutdown");
                    const confirmRow = () => root.locate(popup.contentItem, "sessionConfirm");
                    const confirmLabel = root.locate(popup.contentItem, "sessionConfirmLabel");
                    waitFor(() => sessionTrigger.visible && sessionTrigger.width > 0,
                            "Session row is missing");
                    verify(!lock.visible, "Session actions are expanded by default");
                    mouseClick(sessionTrigger, sessionTrigger.width / 2, sessionTrigger.height / 2);
                    waitFor(() => lock.visible && logout.visible, "Session actions did not open");
                    mouseClick(lock, lock.width / 2, lock.height / 2);
                    compare(SystemState.lastAction, "session-lock");
                    waitFor(() => !lock.visible, "Locking did not close the session actions");
                    mouseClick(sessionTrigger, sessionTrigger.width / 2, sessionTrigger.height / 2);
                    waitFor(() => logout.visible, "Session actions did not reopen");
                    mouseClick(logout, logout.width / 2, logout.height / 2);
                    waitFor(() => confirmRow().visible, "Log out did not ask for confirmation");
                    compare(confirmLabel.text, "Log out?");
                    compare(SystemState.lastAction, "session-lock");
                    const cancel = root.locate(popup.contentItem, "sessionCancel");
                    mouseClick(cancel, cancel.width / 2, cancel.height / 2);
                    waitFor(() => !confirmRow().visible && logout.visible,
                            "Cancel did not bring the session actions back");
                    mouseClick(shutdown, shutdown.width / 2, shutdown.height / 2);
                    waitFor(() => confirmRow().visible, "Shut down did not ask for confirmation");
                    compare(confirmLabel.text, "Shut down?");
                    const confirmYes = root.locate(popup.contentItem, "sessionConfirmYes");
                    mouseClick(confirmYes, confirmYes.width / 2, confirmYes.height / 2);
                    compare(SystemState.lastAction, "session-shutdown");
                    waitFor(() => !confirmRow().visible && !lock.visible,
                            "The confirmation stayed open after confirming");
                    mouseClick(close, close.width / 2, close.height / 2);
                    verify(!popup.visible, "Close button did not dismiss controls");
                    console.log("INTERACTION_OK");
                } catch (error) {
                    console.error("INTERACTION_FAILED", error);
                }
                Qt.quit();
            }
        }
    }
}
