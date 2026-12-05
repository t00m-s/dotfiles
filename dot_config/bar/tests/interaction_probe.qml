import QtQuick
import QtTest
import Quickshell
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
                wait(70);
                verify(SystemState.controlCount > previousCommands, "Hardware updates waited until release");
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
                    console.log("INTERACTION_OK");
                } catch (error) {
                    console.error("INTERACTION_FAILED", error);
                }
                Qt.quit();
            }
        }
    }
}
