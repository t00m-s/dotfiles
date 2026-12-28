# Mocha bar · Quickshell

A standalone Hyprland bar inspired by your Waybar layout and Noctalia's rounded,
quiet panels. Catppuccin Mocha/Latte, lavender workspace pills, compact telemetry and
a shared quick-controls popup. This is not a Noctalia fork and does not require it.

## Run

Requires **Quickshell 0.2+**, with Hyprland and system-tray support, Qt Quick
Controls/Layouts, Python 3, `ip` (iproute2), `wpctl` (WirePlumber),
`brightnessctl`, and `hyprctl` (ships with Hyprland; used once to detect the
dispatcher syntax). The session row additionally uses `hyprlock`, `loginctl` and
`systemctl`; the power profile selector needs `power-profiles-daemon` to be able
to change anything. The font defaults to your existing **CommitMono Nerd Font**.
Install Quickshell using your distribution's packages:
<https://quickshell.org/docs/guide/install-setup/>.

```sh
quickshell -p ~/.config/bar/shell.qml
```

Quickshell watches the configuration and reloads changes. Your existing Waybar
configuration has not been modified. Both bars reserve space if run together;
for a clean preview, stop your current Waybar instance first. Only one active
system-tray host is recommended.

Once you want to replace Waybar, manually replace its startup command in your
Hyprland configuration with:

```ini
exec-once = quickshell -p ~/.config/bar/shell.qml
```

## Included

- A top bar on each monitor, showing only existing Hyprland workspaces (no empty
  numbered placeholders); click to switch, scroll to cycle existing workspaces on that monitor.
- Focused window title with full-title hover tooltip.
- CPU/GPU temperature, CPU utilization, memory utilization; detailed tooltips.
- Time and date (date moves to the time tooltip on narrower screens).
- Click the date for a Monday-first calendar with month navigation, today's date
  highlighted, day selection and a Today button. Click outside, the date again,
  or Close to dismiss. On narrow screens, click the time instead. The calendar
  follows the theme and has square top corners with rounded bottom corners.
- Native StatusNotifier tray: left-click activate, right-click menu,
  middle-click secondary action, and scrolling.
- Caffeine mode chip beside the tray icons: a coffee cup means the system will not
  sleep, the sleep icon means it may. Left-click toggles it and posts a short
  desktop notification with the new state. While enabled the bar holds a single
  `systemd-inhibit --what=idle:sleep` lock, so hypridle pauses its dim, lock, DPMS
  and suspend listeners, and logind refuses suspend requests. The lock is a real
  process, not a bar setting: it is released when you toggle it off and it survives
  a Quickshell reload, including a crash or manual restart.
- Network interface, IP address and live receive/transmit rates. A route/link
  indicates local connectivity, not guaranteed Internet access. Works without
  NetworkManager; supports IPv4 and IPv6 default routes.
- Volume and brightness: scroll in 5% steps, click for sliders. Right/middle-click
  volume to mute. The popup closes on an outside click or its close button.
- Wi-Fi and Bluetooth radio switches in the popup, each showing its power state,
  plus a single airplane switch that turns every radio off (and back on) at once.
  Wi-Fi is read and toggled through iwd's D-Bus interface or, when iwd is not
  running, through NetworkManager's `nmcli`; Bluetooth goes through
  `bluetoothctl`. Hardware without an adapter hides the switch instead of
  showing a dead control, and a refused change is reported in the popup.
- Output devices behind the current one: the volume section shows a single row
  with the active sink and drops down the other sinks on click. Picking one runs
  `wpctl set-default`; the row always names the sink audio actually plays
  through. Sinks are listed with `wpctl list audio sinks`, so descriptions come
  from `wpctl inspect` and are cached until the hardware changes.
- Power profile selector when `power-profiles-daemon` is installed: one chip per
  profile it reports, current one highlighted. Without the daemon the bar still
  shows the ACPI `platform_profile` but labels it read-only, because that file is
  root-writable only and the bar runs no privileged commands.
- A session row that drops down Lock, Suspend, Log out, Restart and Shut down.
  Lock runs `hyprlock` (skipped when it is already running); log out asks
  Hyprland's exit dispatcher in whichever syntax the compositor accepts and falls
  back to `loginctl terminate-session`; suspend, restart and shut down use
  `systemctl`. Log out, Restart and Shut down ask for confirmation inside the
  popup first, and the confirmation is dropped when the popup closes.
- Battery percentage, charging/AC status and low-battery color on the right;
  hidden automatically on systems without a battery.
- A straight, edge-to-edge bar with no outer gaps. Stats and clock share one
  center block. Left and right sections are matching blocks with square outer
  ends and rounded inner ends. Hover effects and tooltips are disabled by default.

## Customize

Click volume, brightness, or network to open **Quick controls**, then use the
**System / Light / Dark** selector under Appearance. **System is the default**:
the entire bar and popup follow your system's light/dark preference automatically,
switching between Catppuccin Latte and Mocha on every monitor. Light and Dark are
manual overrides. Your choice is saved in `appearance.ini` next to `Theme.qml`
and restored after restarting. This changes only this bar, not your desktop/GTK theme.

Automatic detection listens to the freedesktop Settings portal's
`org.freedesktop.appearance` / `color-scheme` setting using `gdbus` (GLib). If the
portal is unavailable or has no preference, it follows Qt's platform color scheme,
falling back to dark when neither source supplies one. On Hyprland, your portal
backend must expose the Settings interface (commonly `xdg-desktop-portal-gtk`).
Changing only a GTK theme name, without publishing a color-scheme preference,
does not necessarily count as a system light/dark switch.

Edit `Settings.qml` for bar dimensions, clock format, polling,
backlight selection, or an optional network settings command. Edit `Theme.qml`
for colors and font. The title follows the **globally focused window**, while
workspace highlights follow each monitor's active workspace.

Session actions deliberately avoid privileged helpers: suspend, restart and shut
down go through `systemctl`, which logind's policy allows for a local active
session without a password. If you run the bar while the session is inactive, a
polkit agent (`hyprpolkitagent` here) would prompt instead. Output devices are
switched through WirePlumber metadata, so the highlighted sink is the one sound
actually uses, not merely the stored preference.

Workspace clicks and scrolling reach Hyprland in whichever dispatcher syntax the
running compositor accepts: the legacy `workspace 2` / `focusmonitor NAME` text,
or the Lua form (`hl.dsp.focus`) that Hyprland 0.57 requires. `HyprDispatch.qml`
probes this once at startup with a no-op dispatcher, so a click works on both
without configuration.

Set `hoverEnabled: true` in `Settings.qml` only if you want hover highlights and
tooltips. Quick controls use a separate overlay layer-shell panel with on-demand
keyboard focus, rather than a native Wayland popup.

Temperature sensors are selected from Linux hwmon. For CPUs, actual die sensors
(AMD **Tccd/Tdie**, Intel **Package id**) take priority over AMD **Tctl**, which
is a control value that may include a vendor offset (often around 10°C). This
matches the CPU temperature btop reports. Tctl is used only when no die sensor is
exposed. GPU **edge** sensors take priority. Unavailable readings display `—`,
rather than a misleading zero. To choose a particular driver, set `cpuSensor` or
`gpuSensor` to its hwmon name, e.g. `k10temp` / `amdgpu`.

### Laptop and desktop GPU support

`gpuProfile: "auto"` (the default) makes the same configuration portable:

- **Hybrid laptop:** an internal eDP/LVDS connector plus AMD and NVIDIA DRM
  cards enables the existing HDMI-gated behavior described below.
- **Desktop / single GPU:** monitor the GPU driving a connected display,
  regardless of HDMI or DisplayPort. If no output is connected, use the boot
  GPU, falling back to the first detected GPU. AMD uses hwmon; NVIDIA uses its
  hwmon sensor when available or `nvidia-smi` addressed by PCI ID otherwise.
  No iGPU or HDMI connection is required, and `queryNvidia` need not be enabled.

Your **Radeon RX 9070 XT** follows the AMD path: read the `amdgpu` hwmon **edge**
temperature, preferring it over junction/hotspot and memory temperatures. No
NVIDIA tool is invoked for this GPU. Leave `gpuProfile: "auto"` to use the same
files on both machines; `gpuProfile: "desktop"` is an optional desktop override.

If auto-detection is unsuitable, set `gpuProfile: "desktop"` on your desktop
or `gpuProfile: "laptop"` for the original AMD/NVIDIA laptop behavior. The latter
assumes an AMD integrated GPU; it is not a universal laptop hardware detector.
In desktop mode, if DRM GPU discovery is unavailable, `nvidia-smi` is used as a
fallback. Install it with your NVIDIA driver if applicable.

On the hybrid laptop, `gpuFollowHdmi: true` switches the GPU temperature:
AMD normally; the GPU owning a **connected HDMI port** when plugged in. On this
machine HDMI is wired to NVIDIA. The monitor checks DRM connector status at each
sample, uses the corresponding GPU's hwmon sensor if available, otherwise queries
that NVIDIA GPU by PCI ID with `nvidia-smi`. Unplugging immediately stops NVIDIA
queries and switches back to AMD at the next sample. Missing HDMI GPU readings
display `—`, not AMD's temperature mislabeled as NVIDIA. A nonempty `gpuSensor`
is a manual override and disables automatic switching.

HDMI connection is a useful gate on this machine, not a general GPU activity
detector: NVIDIA can also run compute/rendering workloads without a display.
This does not control GPU power or enable/disable displays. To use the original
sensor-selection behavior, set `gpuFollowHdmi: false`; `queryNvidia: true` then
allows NVIDIA querying when no GPU hwmon sensor is available (off by default
because querying can wake a sleeping GPU).

Battery and brightness widgets hide automatically if the machine lacks a
battery or Linux backlight. This keeps the desktop bar free of unavailable
laptop controls. External-monitor DDC/CI brightness is not implemented.

On the laptop, your AMD backlight is selected automatically; you can explicitly set
`backlightDevice: "amdgpu_bl1"`.

Volume uses the default PipeWire output and caps changes at 100%. Brightness
changes stay above zero; this controls a Linux backlight, **not external-monitor
DDC/CI brightness**. If brightness writes fail, check your distribution's
brightnessctl/udev permissions. No privileged commands are run by this config.
Telemetry readings refresh every two seconds by default.
Slider gestures are continuous, with hardware updates throttled to roughly
50 ms and the final value flushed on release. Pending absolute changes are
coalesced so outdated values do not build up; confirmed volume/brightness values
update the bar immediately. Idle thumb/track changes animate briefly, while
dragging follows the pointer directly without animation lag.

## Checks / troubleshooting

```sh
python3 ~/.config/bar/scripts/monitor.py sample --gpu-follow-hdmi
python3 -m unittest discover -s ~/.config/bar/tests -v
```

`sample` is read-only. Its first CPU/rate reading is `null`, since those need two
samples. Use `stream` to inspect subsequent readings. Missing tools or sensors
are tolerated. Action failures appear in the popup.

Caffeine mode is equally scriptable: `python3 ~/.config/bar/scripts/monitor.py
caffeine-toggle` toggles the same lock as the chip, and `systemd-inhibit --list`
shows the bar's `Caffeine mode` entry while it is held. The recorded PID lives in
`$XDG_RUNTIME_DIR/bar-caffeine.pid`; a stale or recycled entry is ignored and
cleaned up, so a leftover file never fakes an active lock. This needs systemd's
`systemd-inhibit` and logind, and hypridle's `general:ignore_systemd_inhibit` must
stay `false` (the default) for caffeine mode to pause its listeners. The toggle
notification uses `notify-send`, so it needs libnotify and a running notification
daemon; without them the toggle still works, silently.

The configuration loads in Quickshell 0.3.2. Theme tests run in an isolated,
windowless instance and check system light/dark updates, manual overrides and
persistence without changing your desktop preference. If a tray application is
missing, quit other tray hosts and restart the application. Missing glyphs
usually mean the configured Nerd Font is unavailable.

The interaction test also sends synthetic pointer clicks through an isolated
copy of the full bar: it opens controls, selects Dark/Light and closes controls.
It also drags and clicks both sliders, checking that stale telemetry does not
reset their thumbs, and clicks the Wi-Fi, Bluetooth and airplane switches,
checking that each reports its own action and that they disappear when no
adapter exists. The power profile, output device and session rows are exercised
too, including the confirmation step for logging out and shutting down. Hardware
controls are mocked, so tests never change your real volume, brightness, radios,
output device or Bluetooth state, and never lock, suspend or power off the
machine.

If Qt logs `qt.qpa.wayland.textinput` / `Trying to disable ... but ... is focused`
when opening controls, it is a Wayland text-input focus warning, not a hardware
control error. This bar has no text-entry fields, so you can use Qt's compose
input context just for this process. Stop the existing bar, then launch:

```sh
QT_IM_MODULE=compose quickshell -p ~/.config/bar/shell.qml
```

The environment change requires restarting, not merely reloading the QML. It
does not change your desktop's input-method settings or hide unrelated warnings.
It requires QtTest and a running Wayland session, briefly displaying a test bar;
it does not move your pointer or change the real bar's saved theme.
