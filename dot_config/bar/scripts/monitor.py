#!/usr/bin/env python3
"""Small, dependency-free Linux telemetry bridge for the Quickshell UI."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time


def read(path, default=""):
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return default


def run(args, timeout=2):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def execute(command, timeout=3):
    """Run a control command, raising a message the popup can display."""
    if not shutil.which(command[0]):
        raise RuntimeError(f"{command[0]} is not installed")
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{command[0]} timed out") from exc
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip()
                           or f"{command[0]} failed")
    return result


def cpu_ticks(text):
    """Guest time is already counted in user/nice: only sum the first 8 fields."""
    values = [int(value) for value in text.splitlines()[0].split()[1:9]]
    return sum(values), values[3] + values[4]


def cpu_usage(previous, current):
    if previous is None or current[0] <= previous[0]:
        return None
    total = current[0] - previous[0]
    idle = current[1] - previous[1]
    return round(max(0, min(100, 100 * (total - idle) / total)), 1)


def memory_usage(text):
    fields = {}
    for line in text.splitlines():
        key, value = line.split(":", 1)
        fields[key] = int(value.split()[0])
    total = fields.get("MemTotal", 0)
    available = fields.get("MemAvailable")
    if available is None:
        available = sum(fields.get(key, 0) for key in ("MemFree", "Buffers", "Cached"))
    used = max(0, total - available)
    return {
        "memory": round(100 * used / total, 1) if total else None,
        "memoryUsedGiB": round(used / 1048576, 2),
        "memoryTotalGiB": round(total / 1048576, 2),
    }


def temperature(kind, override="", hwmon=Path("/sys/class/hwmon"), device_path=None):
    """Prefer CPU package/Tctl and GPU edge, not motherboard/SSD sensors."""
    accepted = {"cpu": {"coretemp", "k10temp", "zenpower", "cpu_thermal"},
                "gpu": {"amdgpu", "nouveau", "i915", "xe", "nvidia"}}[kind]
    candidates = []
    for device in sorted(hwmon.glob("hwmon*")):
        name = read(device / "name")
        if (override and name != override) or (not override and name not in accepted):
            continue
        if device_path is not None and (device / "device").resolve() != device_path.resolve():
            continue
        for sensor in sorted(device.glob("temp*_input")):
            try:
                value = float(read(sensor)) / 1000
            except ValueError:
                continue
            if not -20 <= value <= 150:
                continue
            label = read(sensor.with_name(sensor.name.replace("_input", "_label")))
            label_lower = label.lower()
            if kind == "cpu":
                # Tctl is a control value and may include a vendor offset. Prefer
                # actual die sensors (Tdie/Tccd), as btop and lm-sensors users expect.
                if "tccd" in label_lower or "tdie" in label_lower:
                    priority = 0
                elif "package" in label_lower or "soc temperature" in label_lower:
                    priority = 1
                elif "tctl" in label_lower:
                    priority = 2
                else:
                    priority = 3
            else:
                priority = 0 if any(key in label_lower for key in ("edge", "gpu")) else 1
            candidates.append((priority, name, label, value))
    if not candidates:
        return None, ""
    best_priority = min(item[0] for item in candidates)
    # For multiple CPU packages, report the hottest preferred sensor.
    selected = max((item for item in candidates if item[0] == best_priority), key=lambda item: item[3])
    return round(selected[3], 1), selected[1] + (" / " + selected[2] if selected[2] else "")


def connected_display_gpu(drm=Path("/sys/class/drm"), hdmi_only=False):
    """Map a connected display (HDMI, DP, etc.) to its owning PCI GPU."""
    pattern = "card*-HDMI-*" if hdmi_only else "card*-*"
    for connector in sorted(drm.glob(pattern)):
        if read(connector / "status") != "connected":
            continue
        card = drm / connector.name.split("-", 1)[0]
        device = (card / "device").resolve()
        vendor = read(device / "vendor")
        if vendor in ("0x10de", "0x1002", "0x8086"):
            return device, vendor
    return None


def connected_hdmi_gpu(drm=Path("/sys/class/drm")):
    return connected_display_gpu(drm, hdmi_only=True)


def gpu_cards(drm=Path("/sys/class/drm")):
    cards = []
    for card in sorted(drm.glob("card*")):
        if not re.fullmatch(r"card\d+", card.name):
            continue
        device = (card / "device").resolve()
        vendor = read(device / "vendor")
        if vendor in ("0x10de", "0x1002", "0x8086"):
            cards.append((device, vendor))
    return cards


def hybrid_laptop(drm=Path("/sys/class/drm")):
    internal = any(drm.glob("card*-eDP-*")) or any(drm.glob("card*-LVDS-*"))
    vendors = {vendor for _, vendor in gpu_cards(drm)}
    return internal and {"0x1002", "0x10de"}.issubset(vendors)


def nvidia_temperature(device=""):
    command = ["nvidia-smi"] + (["-i", device] if device else [])
    output = run(command + ["--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"])
    values = [float(line) for line in output.splitlines() if re.fullmatch(r"\d+(\.\d+)?", line)]
    return (max(values), "nvidia-smi") if values else (None, "")


def card_temperature(device, vendor, hwmon):
    default_driver = {"0x10de": "nvidia", "0x1002": "amdgpu", "0x8086": "i915"}[vendor]
    driver_link = device / "driver"
    driver = driver_link.resolve().name if driver_link.exists() else default_driver
    value, sensor = temperature("gpu", driver, hwmon, device_path=device)
    if value is None and vendor == "0x10de":
        value, sensor = nvidia_temperature(device.name)
    return value, sensor or driver + " (unavailable)"


def gpu_temperature(override="", query_nvidia=False, follow_hdmi=False,
                    hwmon=Path("/sys/class/hwmon"), drm=Path("/sys/class/drm"), profile="auto"):
    # Explicit sensor selection takes priority over HDMI auto-switching.
    laptop = profile == "laptop" or (profile == "auto" and hybrid_laptop(drm))
    if follow_hdmi and laptop and not override:
        connected = connected_hdmi_gpu(drm)
        if connected:
            device, vendor = connected
            value, sensor = card_temperature(device, vendor, hwmon)
            return value, sensor + " / HDMI"
        # This machine's integrated GPU is AMD. Do not inspect NVIDIA sensors or
        # run nvidia-smi at all while HDMI is disconnected.
        return temperature("gpu", "amdgpu", hwmon)
    if not laptop and not override:
        # Desktops don't need an HDMI gate: DisplayPort and a lone headless GPU
        # work too. Prefer a connected output, then the boot GPU, then the first.
        cards = gpu_cards(drm)
        target = connected_display_gpu(drm)
        if target is None and cards:
            target = next((card for card in cards if read(card[0] / "boot_vga") == "1"), cards[0])
        if target:
            return card_temperature(*target, hwmon)
    value, sensor = temperature("gpu", override, hwmon)
    if value is None and (query_nvidia or (profile == "desktop" and not override)):
        return nvidia_temperature()
    return value, sensor


def default_interface(text):
    routes = []
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 8 and fields[1] == "00000000" and int(fields[3], 16) & 1:
            routes.append((int(fields[6]), fields[0]))
    return min(routes)[1] if routes else ""


def network_info():
    interface = default_interface(read("/proc/net/route"))
    if not interface:
        # Support IPv6-only connections as well.
        try:
            routes = json.loads(run(["ip", "-j", "-6", "route", "show", "default"]) or "[]")
            interface = min(routes, key=lambda route: route.get("metric", 0)).get("dev", "") if routes else ""
        except (ValueError, TypeError):
            pass
    base = Path("/sys/class/net") / interface
    address = ""
    if interface:
        try:
            devices = json.loads(run(["ip", "-j", "address", "show", "dev", interface]) or "[]")
            addresses = [entry for device in devices for entry in device.get("addr_info", [])
                         if entry.get("scope") == "global"]
            addresses.sort(key=lambda entry: entry.get("family") != "inet")
            address = addresses[0].get("local", "") if addresses else ""
        except (ValueError, TypeError):
            pass
    counters = None
    if interface:
        try:
            counters = (int(read(base / "statistics/rx_bytes")), int(read(base / "statistics/tx_bytes")))
        except ValueError:
            pass
    return {
        "networkInterface": interface,
        # A route is a local link indication, not a claim of Internet access.
        "networkOnline": bool(interface) and read(base / "operstate") not in ("down", "notpresent"),
        "networkWireless": (base / "wireless").exists() or (base / "phy80211").exists(),
        "networkAddress": address,
    }, counters


def volume_info():
    value = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    match = re.search(r"Volume:\s*([\d.]+)", value)
    return {"volume": round(float(match[1]) * 100) if match else None,
            "muted": "[MUTED]" in value}


def brightness_info(device=""):
    args = ["brightnessctl"] + (["-d", device] if device else ["-c", "backlight"])
    fields = run(args + ["-m"]).splitlines()
    if fields:
        columns = fields[0].split(",")
        if len(columns) >= 5:
            try:
                return {"brightness": round(100 * int(columns[2]) / int(columns[4])),
                        "backlightDevice": columns[0]}
            except (ValueError, ZeroDivisionError):
                pass
    return {"brightness": None, "backlightDevice": ""}


def battery_info(supplies=Path("/sys/class/power_supply")):
    batteries = []
    on_ac = False
    for supply in supplies.glob("*"):
        if read(supply / "type") != "Battery":
            on_ac = on_ac or read(supply / "online") == "1"
            continue
        if read(supply / "present", "1") == "0":
            continue
        try:
            capacity = max(0, min(100, float(read(supply / "capacity"))))
        except ValueError:
            continue
        batteries.append((capacity, read(supply / "status", "Unknown")))
    statuses = [status for _, status in batteries]
    charging = "Charging" in statuses
    status = "Charging" if charging else (
        "Full" if statuses and all(value == "Full" for value in statuses)
        else "Discharging" if "Discharging" in statuses else "Not charging"
    )
    return {
        "batteryPresent": bool(batteries),
        "battery": round(sum(capacity for capacity, _ in batteries) / len(batteries)) if batteries else None,
        "batteryCharging": charging,
        "batteryOnAC": on_ac,
        "batteryStatus": status if batteries else "Unavailable",
    }


# Wi-Fi and Bluetooth quick controls. Wi-Fi is read and switched through iwd's
# D-Bus interface when iwd is running, and through NetworkManager's nmcli
# otherwise; Bluetooth goes through BlueZ's bluetoothctl. Machines with neither
# hide the control instead of showing a toggle that cannot work.
IWD_SERVICE = "net.connman.iwd"
IWD_ADAPTER = "net.connman.iwd.Adapter"
IWD_DEVICE = "net.connman.iwd.Device"
IWD_STATION = "net.connman.iwd.Station"


def managed_objects(service):
    """GetManagedObjects as {path: {interface: {property: value}}}."""
    output = run(["busctl", "--json=short", "call", service, "/",
                  "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"])
    try:
        payload = json.loads(output)["data"][0]
        return {path: {name: {prop: entry.get("data")
                              for prop, entry in properties.items()}
                       for name, properties in interfaces.items()}
                for path, interfaces in payload.items()}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {}


def iwd_objects():
    """iwd's adapters and devices, keyed by object path and interface."""
    return managed_objects(IWD_SERVICE) if shutil.which("busctl") else {}


def wifi_info():
    objects = iwd_objects()
    adapters = [interfaces[IWD_ADAPTER] for interfaces in objects.values()
                if IWD_ADAPTER in interfaces]
    devices = [interfaces[IWD_DEVICE] for interfaces in objects.values()
               if IWD_DEVICE in interfaces]
    if adapters or devices:
        return {"wifiPresent": True,
                "wifiEnabled": any(radio.get("Powered") for radio in adapters + devices),
                # iwd reports association on the device's Station interface.
                "wifiConnected": any(interfaces.get(IWD_STATION, {}).get("State") == "connected"
                                     for interfaces in objects.values()),
                "wifiInterface": next((device.get("Name") for device in devices
                                       if device.get("Name")), "")}
    if shutil.which("nmcli"):
        # A stopped NetworkManager answers with an error instead of a state.
        radio = run(["nmcli", "-t", "-f", "WIFI", "general"]).strip()
        if radio in ("enabled", "disabled"):
            wireless = [line.split(":") for line in
                        run(["nmcli", "-t", "-f", "TYPE,STATE,DEVICE", "device"]).splitlines()
                        if line.startswith("wifi:")]
            return {"wifiPresent": bool(wireless), "wifiEnabled": radio == "enabled",
                    "wifiConnected": any(len(fields) > 1 and fields[1] == "connected"
                                         for fields in wireless),
                    "wifiInterface": wireless[0][2] if wireless and len(wireless[0]) > 2 else ""}
    return {"wifiPresent": False, "wifiEnabled": False,
            "wifiConnected": False, "wifiInterface": ""}


def wifi_set(enabled):
    adapters = [path for path, interfaces in iwd_objects().items()
                if IWD_ADAPTER in interfaces]
    if adapters:
        for path in adapters:
            execute(["busctl", "set-property", IWD_SERVICE, path, IWD_ADAPTER,
                     "Powered", "b", "true" if enabled else "false"])
    elif shutil.which("nmcli"):
        execute(["nmcli", "radio", "wifi", "on" if enabled else "off"])
    else:
        raise RuntimeError("No Wi-Fi manager found (iwd or NetworkManager)")
    if wifi_info()["wifiEnabled"] != enabled:
        raise RuntimeError("Wi-Fi did not change its power state")


def bluetooth_info():
    if not shutil.which("bluetoothctl"):
        return {"bluetoothPresent": False, "bluetoothEnabled": False, "bluetoothConnected": 0}
    adapter = run(["bluetoothctl", "show"])
    if "Controller" not in adapter:
        return {"bluetoothPresent": False, "bluetoothEnabled": False, "bluetoothConnected": 0}
    connected = run(["bluetoothctl", "devices", "Connected"])
    return {"bluetoothPresent": True,
            "bluetoothEnabled": "Powered: yes" in adapter,
            "bluetoothConnected": sum(1 for line in connected.splitlines()
                                      if line.startswith("Device "))}


def bluetooth_set(enabled):
    if not bluetooth_info()["bluetoothPresent"]:
        raise RuntimeError("No Bluetooth adapter found")
    execute(["bluetoothctl", "power", "on" if enabled else "off"])
    if bluetooth_info()["bluetoothEnabled"] != enabled:
        raise RuntimeError("Bluetooth did not change its power state")


# Power profile, session actions and audio output devices. Each control hides
# itself when the machine cannot provide it, so the popup never offers a button
# that cannot work.
POWER_PROFILE_FILE = Path("/sys/firmware/acpi/platform_profile")


def power_profile_info():
    """Writable profiles from power-profiles-daemon, else the ACPI platform profile.

    The ACPI file is world-readable but only root-writable, so without the daemon
    the bar can report the current profile but not offer to change it.
    """
    if shutil.which("powerprofilesctl"):
        current = run(["powerprofilesctl", "get"]).strip()
        # Profile names are the only lines in `list` starting with a lowercase.
        profiles = re.findall(r"^\s*\*?\s*([a-z][a-z-]*):", run(["powerprofilesctl", "list"]),
                              re.MULTILINE)
        if current and profiles:
            return {"powerProfile": current, "powerProfiles": profiles}
    current = read(POWER_PROFILE_FILE)
    return {"powerProfile": current, "powerProfiles": []}


def power_profile_set(profile):
    if not shutil.which("powerprofilesctl"):
        raise RuntimeError("power-profiles-daemon is not installed")
    execute(["powerprofilesctl", "set", profile])
    if power_profile_info()["powerProfile"] != profile:
        raise RuntimeError("The power profile did not change")


def spawn_detached(command):
    """Start a program that must outlive this one-shot control process."""
    if not shutil.which(command[0]):
        raise RuntimeError(f"{command[0]} is not installed")
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise RuntimeError(f"{command[0]} could not start: {exc}") from exc


def lock_session():
    """Run the locker this setup binds to its own lock key."""
    if run(["pgrep", "-x", "hyprlock"]):
        return  # already locked
    if shutil.which("hyprlock"):
        spawn_detached(["hyprlock"])
    elif shutil.which("loginctl"):
        execute(["loginctl", "lock-session"])
    else:
        raise RuntimeError("No screen locker found (hyprlock or loginctl)")


# Hyprland 0.57 evaluates IPC dispatchers as Lua, older releases as plain text.
LOGOUT_REQUESTS = ("hl.dsp.exit()", "exit")

SESSION_COMMANDS = {
    "session-suspend": ["systemctl", "suspend"],
    "session-restart": ["systemctl", "reboot"],
    "session-shutdown": ["systemctl", "poweroff"],
}


def logout_session():
    """Exit Hyprland gracefully, otherwise end the logind session."""
    if shutil.which("hyprctl"):
        for request in LOGOUT_REQUESTS:
            try:
                result = subprocess.run(["hyprctl", "dispatch", request],
                                        capture_output=True, text=True, timeout=3)
            except subprocess.TimeoutExpired:
                continue
            if result.returncode == 0:
                return
    session = os.environ.get("XDG_SESSION_ID", "")
    if not session:
        raise RuntimeError("Log out failed: XDG_SESSION_ID is not set")
    execute(["loginctl", "terminate-session", session])


# Output devices. `wpctl list` is machine-readable (id, name, class, default
# marker); descriptions come from `wpctl inspect` and are cached because they
# only change with the hardware.
_sink_descriptions = {}


def sink_description(node_id):
    info = run(["wpctl", "inspect", str(node_id)])
    for key in ("node.description", "node.nick"):
        match = re.search(key + r'\s*=\s*"([^"]*)"', info)
        if match:
            return match.group(1)
    return ""


def audio_sinks(cache=None):
    cache = _sink_descriptions if cache is None else cache
    sinks = []
    for line in run(["wpctl", "list", "audio", "sinks"]).splitlines():
        fields = line.split("\t")
        if len(fields) < 4 or not fields[0].isdigit():
            continue
        name = fields[1]
        if name not in cache:
            cache[name] = sink_description(fields[0]) or name
        sinks.append({"id": int(fields[0]), "name": name,
                      "description": cache[name],
                      "default": fields[3].strip() == "*"})
    return sinks


def audio_sink_set(node_id):
    # PipeWire switches asynchronously, so the popup shows the result of the
    # next telemetry sample instead of a second query here.
    execute(["wpctl", "set-default", str(node_id)])


def airplane_active(wifi, bluetooth):
    """Every radio is off: Wi-Fi and Bluetooth switch together."""
    radios = []
    if wifi["wifiPresent"]:
        radios.append(wifi["wifiEnabled"])
    if bluetooth["bluetoothPresent"]:
        radios.append(bluetooth["bluetoothEnabled"])
    return bool(radios) and not any(radios)


def airplane_set(enabled):
    """Airplane mode on means every radio is off, so the arguments invert."""
    wifi = wifi_info()
    bluetooth = bluetooth_info()
    if not wifi["wifiPresent"] and not bluetooth["bluetoothPresent"]:
        raise RuntimeError("No Wi-Fi or Bluetooth adapter found")
    if wifi["wifiPresent"]:
        wifi_set(not enabled)
    if bluetooth["bluetoothPresent"]:
        bluetooth_set(not enabled)


# Caffeine mode: one logind inhibitor that blocks idle and sleep. hypridle
# honours systemd idle inhibitors by default, so this also pauses its dim, lock,
# dpms and suspend listeners, and logind refuses suspend requests while it runs.
CAFFEINE_MARKER = "Caffeine mode"
CAFFEINE_COMMAND = ["systemd-inhibit", "--what=idle:sleep", "--who=Quickshell bar",
                    f"--why={CAFFEINE_MARKER}", "sleep", "infinity"]


def caffeine_pid_file(runtime=None):
    runtime = runtime or Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
    # Without a per-user runtime directory, avoid clashing with other users.
    suffix = "" if os.environ.get("XDG_RUNTIME_DIR") else f"-{os.getuid()}"
    return runtime / f"bar-caffeine{suffix}.pid"


def caffeine_active(pid_file=None, proc=Path("/proc")):
    """Return the PID of our inhibitor, or None; drop stale state files.

    The recorded PID is only trusted when it still belongs to a live
    systemd-inhibit started for this bar, since PIDs are recycled.
    """
    path = pid_file or caffeine_pid_file()
    try:
        pid = int(path.read_text().strip())
    except (OSError, ValueError):
        pid = 0
    command = read(proc / str(pid) / "cmdline").replace("\0", " ") if pid > 0 else ""
    if pid > 0 and "systemd-inhibit" in command and CAFFEINE_MARKER in command:
        return pid
    try:
        path.unlink()
    except OSError:
        pass
    return None


def caffeine_set(enabled, pid_file=None, proc=Path("/proc")):
    """Hold or release the inhibitor; return whether it is active afterwards."""
    path = pid_file or caffeine_pid_file()
    active = caffeine_active(path, proc)
    if enabled and active is None:
        if not shutil.which(CAFFEINE_COMMAND[0]):
            raise RuntimeError(f"{CAFFEINE_COMMAND[0]} is not installed")
        # Detached, so the inhibitor outlives this one-shot control process.
        process = subprocess.Popen(CAFFEINE_COMMAND, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(process.pid))
    elif not enabled and active is not None:
        try:
            os.kill(active, signal.SIGTERM)
        except OSError:
            pass
        # Report the state only after the inhibitor has actually released.
        for _ in range(50):
            if caffeine_active(path, proc) is None:
                break
            time.sleep(0.02)
    return caffeine_active(path, proc) is not None


def notify(summary, body):
    """Best-effort desktop notification; a missing daemon must not break controls."""
    if not shutil.which("notify-send"):
        return
    try:
        subprocess.run(["notify-send", "--app-name=Quickshell bar", "--urgency=low",
                        "--expire-time=3000", summary, body],
                       capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        pass


class Monitor:
    def __init__(self, args):
        self.args = args
        self.previous_cpu = None
        self.previous_network = None

    def sample(self):
        result = {}
        try:
            current_cpu = cpu_ticks(read("/proc/stat"))
            result["cpu"] = cpu_usage(self.previous_cpu, current_cpu)
            self.previous_cpu = current_cpu
        except (ValueError, IndexError):
            result["cpu"] = None
        try:
            result.update(memory_usage(read("/proc/meminfo")))
        except (ValueError, IndexError):
            result.update(memory=None, memoryUsedGiB=None, memoryTotalGiB=None)
        result["cpuTemp"], result["cpuSensor"] = temperature("cpu", self.args.cpu_sensor)
        result["gpuTemp"], result["gpuSensor"] = gpu_temperature(
            self.args.gpu_sensor, self.args.nvidia, self.args.gpu_follow_hdmi,
            profile=self.args.gpu_profile,
        )
        network, counters = network_info()
        now = time.monotonic()
        interface = network["networkInterface"]
        network.update(networkRx=None, networkTx=None)
        if counters and self.previous_network and self.previous_network[0] == interface:
            _, previous_time, previous = self.previous_network
            elapsed = now - previous_time
            if elapsed > 0:
                network["networkRx"] = max(0, (counters[0] - previous[0]) / elapsed)
                network["networkTx"] = max(0, (counters[1] - previous[1]) / elapsed)
        self.previous_network = (interface, now, counters) if counters else None
        result.update(network)
        result.update(volume_info())
        result.update(brightness_info(self.args.device))
        result.update(battery_info())
        wifi = wifi_info()
        bluetooth = bluetooth_info()
        result.update(wifi)
        result.update(bluetooth)
        result["airplaneActive"] = airplane_active(wifi, bluetooth)
        result.update(power_profile_info())
        result["audioSinks"] = audio_sinks()
        result["caffeineActive"] = caffeine_active() is not None
        return result


def control(action, value, device):
    if action.startswith("caffeine"):
        if caffeine_set(caffeine_active() is None):
            notify("Caffeine on", "The system will not sleep until you turn it off")
        else:
            notify("Caffeine off", "The system may sleep again")
        return
    if action == "wifi-toggle":
        wifi_set(not wifi_info()["wifiEnabled"])
        return
    if action == "bluetooth-toggle":
        bluetooth_set(not bluetooth_info()["bluetoothEnabled"])
        return
    if action == "airplane-toggle":
        airplane_set(not airplane_active(wifi_info(), bluetooth_info()))
        return
    if action == "power-profile-set":
        power_profile_set(value)
        return
    if action == "session-lock":
        lock_session()
        return
    if action == "session-logout":
        logout_session()
        return
    if action in SESSION_COMMANDS:
        execute(SESSION_COMMANDS[action])
        return
    if action == "audio-sink-set":
        audio_sink_set(value)
        return
    if action.startswith("volume"):
        if action == "volume-mute":
            command = ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]
        elif action == "volume-set":
            level = max(0, min(100, numeric(value, action)))
            command = ["wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@",
                       f"{round(level)}%"]
        else:
            amount = max(-100, min(100, numeric(value, action)))
            command = ["wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@",
                       f"{round(abs(amount))}%{'+' if amount >= 0 else '-'}"]
    else:
        command = ["brightnessctl"] + (["-d", device] if device else ["-c", "backlight"])
        # Never dim completely to black. Permissions are handled by brightnessctl/udev.
        command += ["-n1", "set"]
        if action == "brightness-set":
            level = max(1, min(100, numeric(value, action)))
            command += [f"{round(level)}%"]
        else:
            amount = max(-100, min(100, numeric(value, action)))
            command += [f"+{round(amount)}%" if amount >= 0 else f"{round(abs(amount))}%-"]
    execute(command)


def parse_value(text):
    """Sliders send numbers; profiles and output devices send their name."""
    try:
        return int(text)
    except (TypeError, ValueError):
        return text


def numeric(value, action):
    """Percentages arrive as numbers; anything else is a user error."""
    try:
        return float(value)
    except (TypeError, ValueError):
        raise RuntimeError(f"{action} expects a number, not {value!r}") from None


# Actions that need no argument. Everything else requires a value.
NO_VALUE_ACTIONS = {"volume-mute", "caffeine-toggle", "wifi-toggle", "bluetooth-toggle",
                    "airplane-toggle", "session-lock", "session-suspend", "session-logout",
                    "session-restart", "session-shutdown"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stream", "sample", "volume-set", "volume-step",
                                          "volume-mute", "brightness-set", "brightness-step",
                                          "caffeine-toggle", "wifi-toggle", "bluetooth-toggle",
                                          "airplane-toggle", "power-profile-set", "audio-sink-set",
                                          "session-lock", "session-suspend", "session-logout",
                                          "session-restart", "session-shutdown"))
    parser.add_argument("value", nargs="?", type=parse_value)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--cpu-sensor", default="")
    parser.add_argument("--gpu-sensor", default="")
    parser.add_argument("--device", default="")
    parser.add_argument("--nvidia", action="store_true")
    parser.add_argument("--gpu-follow-hdmi", action="store_true")
    parser.add_argument("--gpu-profile", choices=("auto", "desktop", "laptop"), default="auto")
    args = parser.parse_args()
    if args.action not in ("sample", "stream"):
        if args.value is None and args.action not in NO_VALUE_ACTIONS:
            parser.error("this action requires an argument")
        try:
            control(args.action, args.value, args.device)
            # Feed confirmed values back immediately rather than waiting for
            # the next full telemetry sample (which may also query the GPU).
            if args.action.startswith("volume"):
                state = volume_info()
            elif args.action.startswith("brightness"):
                state = brightness_info(args.device)
            elif args.action.startswith("wifi"):
                state = wifi_info()
            elif args.action.startswith("bluetooth"):
                state = bluetooth_info()
            elif args.action == "airplane-toggle":
                wifi, bluetooth = wifi_info(), bluetooth_info()
                state = dict(wifi, **bluetooth,
                             airplaneActive=airplane_active(wifi, bluetooth))
            elif args.action == "power-profile-set":
                state = power_profile_info()
            elif args.action == "audio-sink-set":
                state = {"audioSinks": audio_sinks()}
            elif args.action.startswith("session-"):
                state = None  # Logging out or suspending prints no new state.
            else:
                state = {"caffeineActive": caffeine_active() is not None}
            if state is not None:
                print(json.dumps(state, allow_nan=False), flush=True)
        except (RuntimeError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0
    monitor = Monitor(args)
    try:
        while True:
            start = time.monotonic()
            print(json.dumps(monitor.sample(), allow_nan=False), flush=True)
            if args.action == "sample":
                break
            time.sleep(max(0.1, max(0.5, args.interval) - (time.monotonic() - start)))
    except (KeyboardInterrupt, BrokenPipeError):
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
