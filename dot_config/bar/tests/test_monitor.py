import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("monitor", Path(__file__).parents[1] / "scripts/monitor.py")
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class MonitorTests(unittest.TestCase):
    def hdmi_fixture(self, directory, status="disconnected", laptop=True):
        base = Path(directory)
        drm = base / "drm"
        hwmon = base / "hwmon"
        drm.mkdir()
        hwmon.mkdir()
        amd = base / "0000:06:00.0"
        nvidia = base / "0000:01:00.0"
        for device, vendor in ((amd, "0x1002"), (nvidia, "0x10de")):
            device.mkdir()
            (device / "vendor").write_text(vendor)
        if laptop:
            amd_card = drm / "card1"
            amd_card.mkdir()
            (amd_card / "device").symlink_to(amd, target_is_directory=True)
            internal = drm / "card1-eDP-1"
            internal.mkdir()
            (internal / "status").write_text("connected")
        card = drm / "card9"
        card.mkdir()
        (card / "device").symlink_to(nvidia, target_is_directory=True)
        connector = drm / "card9-HDMI-A-1"
        connector.mkdir()
        (connector / "status").write_text(status)
        sensor = hwmon / "hwmon0"
        sensor.mkdir()
        (sensor / "name").write_text("amdgpu")
        (sensor / "device").symlink_to(amd, target_is_directory=True)
        (sensor / "temp1_input").write_text("45000")
        (sensor / "temp1_label").write_text("edge")
        return drm, hwmon, connector, nvidia

    @patch.object(monitor, "run", return_value="61")
    def test_nvidia_desktop_without_hdmi_or_igpu(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, nvidia = self.hdmi_fixture(directory, laptop=False)
            self.assertFalse(monitor.hybrid_laptop(drm))
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (61, "nvidia-smi"))
            self.assertEqual(mocked.call_args.args[0][:3], ["nvidia-smi", "-i", nvidia.name])

    @patch.object(monitor, "run", return_value="62")
    def test_nvidia_desktop_displayport(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, nvidia = self.hdmi_fixture(directory, laptop=False)
            displayport = drm / "card9-DP-1"
            displayport.mkdir()
            (displayport / "status").write_text("connected")
            self.assertEqual(monitor.connected_display_gpu(drm), (nvidia, "0x10de"))
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (62, "nvidia-smi"))

    @patch.object(monitor, "run")
    def test_amd_desktop_uses_hwmon(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, device = self.hdmi_fixture(directory, laptop=False)
            (device / "vendor").write_text("0x1002")
            sensor_link = hwmon / "hwmon0/device"
            sensor_link.unlink()
            sensor_link.symlink_to(device, target_is_directory=True)
            # Radeon RX 9070 XT / RDNA4: use edge, not the hotter junction or
            # memory sensor, even when all three are exposed by amdgpu.
            sensor = hwmon / "hwmon0"
            (sensor / "temp2_input").write_text("78000")
            (sensor / "temp2_label").write_text("junction")
            (sensor / "temp3_input").write_text("65000")
            (sensor / "temp3_label").write_text("mem")
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (45, "amdgpu / edge"))
            mocked.assert_not_called()

    @patch.object(monitor, "run", return_value="63")
    def test_explicit_desktop_profile_without_drm(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory)
            self.assertEqual(monitor.gpu_temperature(profile="desktop", hwmon=empty, drm=empty),
                             (63, "nvidia-smi"))

    @patch.object(monitor, "run", return_value="70")
    def test_hdmi_connect_and_unplug_switch_gpu(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, connector, nvidia = self.hdmi_fixture(directory)
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (45, "amdgpu / edge"))
            mocked.assert_not_called()
            (connector / "status").write_text("connected")
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (70, "nvidia-smi / HDMI"))
            command = mocked.call_args.args[0]
            self.assertEqual(command[:3], ["nvidia-smi", "-i", nvidia.name])
            (connector / "status").write_text("disconnected")
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (45, "amdgpu / edge"))
            mocked.assert_called_once()

    @patch.object(monitor, "run", return_value="")
    def test_unavailable_hdmi_gpu_does_not_mislabel_amd(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, _ = self.hdmi_fixture(directory, "connected")
            value, sensor = monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm)
            self.assertIsNone(value)
            self.assertEqual(sensor, "nvidia (unavailable) / HDMI")

    @patch.object(monitor, "run")
    def test_explicit_gpu_sensor_overrides_hdmi(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, _ = self.hdmi_fixture(directory, "connected")
            self.assertEqual(monitor.gpu_temperature("amdgpu", follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (45, "amdgpu / edge"))
            mocked.assert_not_called()

    @patch.object(monitor, "run")
    def test_hdmi_gpu_uses_hwmon_when_available(self, mocked):
        with tempfile.TemporaryDirectory() as directory:
            drm, hwmon, _, nvidia = self.hdmi_fixture(directory, "connected")
            sensor = hwmon / "hwmon1"
            sensor.mkdir()
            (sensor / "name").write_text("nvidia")
            (sensor / "device").symlink_to(nvidia, target_is_directory=True)
            (sensor / "temp1_input").write_text("65000")
            (sensor / "temp1_label").write_text("GPU")
            self.assertEqual(monitor.gpu_temperature(follow_hdmi=True, hwmon=hwmon, drm=drm),
                             (65, "nvidia / GPU / HDMI"))
            mocked.assert_not_called()

    def test_cpu_does_not_double_count_guest(self):
        self.assertEqual(monitor.cpu_ticks("cpu 100 20 30 400 10 5 5 0 50 10"), (570, 410))

    def caffeine_proc(self, directory):
        """Fake /proc holding only our inhibitor process."""
        proc = Path(directory) / "proc"
        process = proc / "4242"
        process.mkdir(parents=True)
        (process / "cmdline").write_text(chr(0).join(
            ["systemd-inhibit", "--what=idle:sleep", "--why=Caffeine mode",
             "sleep", "infinity"]) + chr(0))
        return proc

    def test_caffeine_holds_an_idle_and_sleep_inhibitor(self):
        self.assertIn("--what=idle:sleep", monitor.CAFFEINE_COMMAND)
        self.assertEqual(monitor.CAFFEINE_COMMAND[-2:], ["sleep", "infinity"])

    def test_caffeine_state_requires_a_live_inhibitor(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "bar-caffeine.pid"
            proc = self.caffeine_proc(directory)
            # No state file at all.
            self.assertIsNone(monitor.caffeine_active(pid_file, proc))
            # Stale file: the recorded process is gone.
            pid_file.write_text("4242")
            (proc / "4242" / "cmdline").unlink()
            self.assertIsNone(monitor.caffeine_active(pid_file, proc))
            self.assertFalse(pid_file.exists())
            # Live inhibitor recorded in the state file.
            (proc / "4242" / "cmdline").write_text(chr(0).join(
                ["systemd-inhibit", "--why=Caffeine mode", "sleep", "infinity"]))
            pid_file.write_text("4242")
            self.assertEqual(monitor.caffeine_active(pid_file, proc), 4242)
            self.assertTrue(pid_file.exists())

    def test_caffeine_rejects_a_recycled_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "bar-caffeine.pid"
            proc = self.caffeine_proc(directory)
            (proc / "4242" / "cmdline").write_text(chr(0).join(["firefox", "--new-window"]))
            pid_file.write_text("4242")
            self.assertIsNone(monitor.caffeine_active(pid_file, proc))
            self.assertFalse(pid_file.exists())

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/systemd-inhibit")
    @patch.object(monitor.subprocess, "Popen")
    def test_caffeine_enable_spawns_a_detached_inhibitor(self, popen, which):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "bar-caffeine.pid"
            proc = Path(directory) / "proc"
            proc.mkdir()

            def spawn(command, **kwargs):
                (proc / "4242").mkdir()
                (proc / "4242" / "cmdline").write_text(chr(0).join(
                    ["systemd-inhibit", "--why=Caffeine mode", "sleep", "infinity"]))
                return type("Process", (), {"pid": 4242})()

            popen.side_effect = spawn
            self.assertTrue(monitor.caffeine_set(True, pid_file, proc))
            self.assertEqual(popen.call_args.args[0], monitor.CAFFEINE_COMMAND)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            self.assertEqual(pid_file.read_text(), "4242")

    @patch.object(monitor.os, "kill")
    def test_caffeine_disable_releases_the_inhibitor(self, kill):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "bar-caffeine.pid"
            proc = self.caffeine_proc(directory)
            pid_file.write_text("4242")

            def terminate(pid, sig):
                self.assertEqual((pid, sig), (4242, monitor.signal.SIGTERM))
                (proc / "4242" / "cmdline").unlink()

            kill.side_effect = terminate
            self.assertFalse(monitor.caffeine_set(False, pid_file, proc))
            kill.assert_called_once()
            self.assertFalse(pid_file.exists())

    @patch.object(monitor.shutil, "which", return_value=None)
    def test_caffeine_needs_systemd_inhibit(self, which):
        with tempfile.TemporaryDirectory() as directory:
            proc = Path(directory) / "proc"
            proc.mkdir()
            with self.assertRaises(RuntimeError):
                monitor.caffeine_set(True, Path(directory) / "bar-caffeine.pid", proc)

    @patch.object(monitor, "notify")
    @patch.object(monitor, "caffeine_set", return_value=True)
    @patch.object(monitor, "caffeine_active", return_value=None)
    def test_caffeine_toggle_keeps_the_system_awake(self, active, caffeine_set, notify):
        monitor.control("caffeine-toggle", None, "")
        caffeine_set.assert_called_once_with(True)
        notify.assert_called_once_with("Caffeine on",
                                       "The system will not sleep until you turn it off")

    @patch.object(monitor, "notify")
    @patch.object(monitor, "caffeine_set", return_value=False)
    @patch.object(monitor, "caffeine_active", return_value=4242)
    def test_caffeine_toggle_allows_sleep_again(self, active, caffeine_set, notify):
        monitor.control("caffeine-toggle", None, "")
        caffeine_set.assert_called_once_with(False)
        notify.assert_called_once_with("Caffeine off", "The system may sleep again")

    @patch.object(monitor.shutil, "which", return_value=None)
    @patch.object(monitor.subprocess, "run")
    def test_notification_is_optional(self, run, which):
        monitor.notify("Caffeine on", "body")
        run.assert_not_called()

    def test_battery_and_ac_status(self):
        with tempfile.TemporaryDirectory() as directory:
            supplies = Path(directory)
            battery = supplies / "BAT0"
            battery.mkdir()
            (battery / "type").write_text("Battery")
            (battery / "capacity").write_text("63")
            (battery / "status").write_text("Charging")
            ac = supplies / "AC"
            ac.mkdir()
            (ac / "type").write_text("Mains")
            (ac / "online").write_text("1")
            result = monitor.battery_info(supplies)
            self.assertEqual(result["battery"], 63)
            self.assertTrue(result["batteryCharging"])
            self.assertTrue(result["batteryOnAC"])
            (battery / "present").write_text("0")
            self.assertFalse(monitor.battery_info(supplies)["batteryPresent"])

    def test_cpu_delta(self):
        self.assertIsNone(monitor.cpu_usage(None, (100, 50)))
        self.assertEqual(monitor.cpu_usage((100, 50), (200, 75)), 75)
        self.assertIsNone(monitor.cpu_usage((200, 75), (200, 75)))

    def test_memory_available(self):
        result = monitor.memory_usage("MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB")
        self.assertEqual(result["memory"], 60)

    def test_route_uses_lowest_metric(self):
        text = "Iface Destination Gateway Flags RefCnt Use Metric Mask\nwlan0 00000000 1 0003 0 0 600 00000000\neth0 00000000 1 0003 0 0 100 00000000"
        self.assertEqual(monitor.default_interface(text), "eth0")
        self.assertEqual(monitor.default_interface(""), "")

    def test_temperature_prefers_package_over_core(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "hwmon0"
            device.mkdir()
            (device / "name").write_text("coretemp")
            (device / "temp1_label").write_text("Package id 0")
            (device / "temp1_input").write_text("55000")
            (device / "temp2_label").write_text("Core 0")
            (device / "temp2_input").write_text("65000")
            self.assertEqual(monitor.temperature("cpu", hwmon=Path(directory)), (55, "coretemp / Package id 0"))
            self.assertEqual(monitor.temperature("gpu", hwmon=Path(directory)), (None, ""))

    def test_amd_prefers_ccd_die_over_tctl(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "hwmon0"
            device.mkdir()
            (device / "name").write_text("k10temp")
            (device / "temp1_label").write_text("Tctl")
            (device / "temp1_input").write_text("47625")
            (device / "temp3_label").write_text("Tccd1")
            (device / "temp3_input").write_text("40250")
            (device / "temp4_label").write_text("Tccd2")
            (device / "temp4_input").write_text("37250")
            value, sensor = monitor.temperature("cpu", hwmon=Path(directory))
            self.assertEqual((value, sensor), (40.2, "k10temp / Tccd1"))

    def test_tctl_is_used_when_no_die_sensor_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "hwmon0"
            device.mkdir()
            (device / "name").write_text("k10temp")
            (device / "temp1_label").write_text("Tctl")
            (device / "temp1_input").write_text("47625")
            self.assertEqual(monitor.temperature("cpu", hwmon=Path(directory)),
                             (47.6, "k10temp / Tctl"))

    @patch.object(monitor, "run", return_value="Volume: 0.42 [MUTED]")
    def test_volume(self, mocked):
        self.assertEqual(monitor.volume_info(), {"volume": 42, "muted": True})

    @patch.object(monitor, "run", return_value="panel,backlight,50,50%,100")
    def test_brightness(self, mocked):
        self.assertEqual(monitor.brightness_info()["brightness"], 50)

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/wpctl")
    @patch.object(monitor.subprocess, "run")
    def test_volume_clamped(self, mocked, which):
        mocked.return_value.returncode = 0
        monitor.control("volume-set", 200, "")
        self.assertEqual(mocked.call_args.args[0][-1], "100%")

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/brightnessctl")
    @patch.object(monitor.subprocess, "run")
    def test_brightness_floor(self, mocked, which):
        mocked.return_value.returncode = 0
        monitor.control("brightness-set", 0, "panel")
        self.assertEqual(mocked.call_args.args[0][-1], "1%")
        self.assertIn("panel", mocked.call_args.args[0])
        self.assertIn("-n1", mocked.call_args.args[0])

    def iwd_payload(self, powered=True, state="connected"):
        """A busctl --json GetManagedObjects answer with one adapter/device."""
        return json.dumps({"type": "a{oa{sa{sv}}}", "data": [{
            "/net/connman/iwd/0": {"net.connman.iwd.Adapter": {
                "Powered": {"type": "b", "data": powered}}},
            "/net/connman/iwd/0/4": {
                "net.connman.iwd.Device": {
                    "Name": {"type": "s", "data": "wlan0"},
                    "Powered": {"type": "b", "data": powered}},
                "net.connman.iwd.Station": {"State": {"type": "s", "data": state}}},
        }]})

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/busctl")
    @patch.object(monitor, "run")
    def test_wifi_reads_iwd(self, mocked, which):
        mocked.return_value = self.iwd_payload()
        self.assertEqual(monitor.wifi_info(), {
            "wifiPresent": True, "wifiEnabled": True,
            "wifiConnected": True, "wifiInterface": "wlan0"})

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/busctl")
    @patch.object(monitor, "run")
    def test_wifi_reports_a_radio_that_is_off(self, mocked, which):
        mocked.return_value = self.iwd_payload(powered=False, state="disconnected")
        info = monitor.wifi_info()
        self.assertFalse(info["wifiEnabled"])
        self.assertFalse(info["wifiConnected"])

    @patch.object(monitor.shutil, "which",
                  side_effect=lambda tool: "/usr/bin/nmcli" if tool == "nmcli" else None)
    @patch.object(monitor, "run")
    def test_wifi_reads_network_manager(self, mocked, which):
        mocked.side_effect = lambda args, timeout=2: {
            "general": "enabled", "device": "wifi:connected:wlan0"}[args[-1]]
        self.assertEqual(monitor.wifi_info(), {
            "wifiPresent": True, "wifiEnabled": True,
            "wifiConnected": True, "wifiInterface": "wlan0"})

    @patch.object(monitor.shutil, "which", return_value=None)
    def test_wifi_is_hidden_without_a_manager(self, which):
        self.assertFalse(monitor.wifi_info()["wifiPresent"])

    @patch.object(monitor, "wifi_info", return_value={"wifiEnabled": False})
    @patch.object(monitor, "iwd_objects", return_value={
        "/net/connman/iwd/0": {"net.connman.iwd.Adapter": {}}})
    @patch.object(monitor.shutil, "which", return_value="/usr/bin/busctl")
    @patch.object(monitor.subprocess, "run")
    def test_wifi_toggle_powers_the_adapter(self, executed, which, objects, info):
        executed.return_value.returncode = 0
        monitor.wifi_set(False)
        self.assertEqual(executed.call_args.args[0], [
            "busctl", "set-property", "net.connman.iwd", "/net/connman/iwd/0",
            "net.connman.iwd.Adapter", "Powered", "b", "false"])

    @patch.object(monitor, "wifi_info", return_value={"wifiEnabled": True})
    @patch.object(monitor, "iwd_objects", return_value={
        "/net/connman/iwd/0": {"net.connman.iwd.Adapter": {}}})
    @patch.object(monitor.shutil, "which", return_value="/usr/bin/busctl")
    @patch.object(monitor.subprocess, "run")
    def test_wifi_toggle_reports_a_refused_change(self, executed, which, objects, info):
        executed.return_value.returncode = 0
        with self.assertRaises(RuntimeError):
            monitor.wifi_set(False)

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/bluetoothctl")
    @patch.object(monitor, "run")
    def test_bluetooth_reads_bluez(self, mocked, which):
        mocked.side_effect = lambda args, timeout=2: {
            "show": "Controller 38:8D:3D:F5:A1:37 (public)\n\tPowered: yes\n",
            "Connected": "Device 74:77:86:81:A1:AD AirPods\n"}.get(args[-1], "")
        self.assertEqual(monitor.bluetooth_info(), {
            "bluetoothPresent": True, "bluetoothEnabled": True, "bluetoothConnected": 1})

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/bluetoothctl")
    @patch.object(monitor, "run", return_value="No default controller available")
    def test_bluetooth_is_hidden_without_an_adapter(self, mocked, which):
        self.assertFalse(monitor.bluetooth_info()["bluetoothPresent"])

    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": True, "bluetoothEnabled": False})
    @patch.object(monitor.shutil, "which", return_value="/usr/bin/bluetoothctl")
    @patch.object(monitor.subprocess, "run")
    def test_bluetooth_toggle_powers_the_adapter(self, executed, which, info):
        executed.return_value.returncode = 0
        monitor.bluetooth_set(False)
        self.assertEqual(executed.call_args.args[0], ["bluetoothctl", "power", "off"])

    PPD_LIST = """  performance:
    CpuDriver:  amd_pstate
    PlatformDriver: platform_profile
  * balanced:
    CpuDriver:  amd_pstate
  power-saver:
    CpuDriver:  amd_pstate
"""

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/powerprofilesctl")
    @patch.object(monitor, "run")
    def test_power_profiles_come_from_the_daemon(self, mocked, which):
        mocked.side_effect = lambda args, timeout=2: {
            "get": "balanced", "list": self.PPD_LIST}[args[-1]]
        self.assertEqual(monitor.power_profile_info(), {
            "powerProfile": "balanced",
            "powerProfiles": ["performance", "balanced", "power-saver"]})

    @patch.object(monitor.shutil, "which", return_value=None)
    def test_power_profile_is_read_only_without_the_daemon(self, which):
        with tempfile.TemporaryDirectory() as directory:
            platform = Path(directory) / "platform_profile"
            platform.write_text("balanced\n")
            with patch.object(monitor, "POWER_PROFILE_FILE", platform):
                self.assertEqual(monitor.power_profile_info(),
                                 {"powerProfile": "balanced", "powerProfiles": []})

    @patch.object(monitor.shutil, "which", return_value=None)
    def test_power_profile_is_hidden_without_any_source(self, which):
        with patch.object(monitor, "POWER_PROFILE_FILE", Path("/nonexistent/platform_profile")):
            self.assertEqual(monitor.power_profile_info(),
                             {"powerProfile": "", "powerProfiles": []})

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/powerprofilesctl")
    @patch.object(monitor, "power_profile_info", return_value={"powerProfile": "performance"})
    @patch.object(monitor.subprocess, "run")
    def test_power_profile_set_uses_the_daemon(self, executed, info, which):
        executed.return_value.returncode = 0
        monitor.power_profile_set("performance")
        self.assertEqual(executed.call_args.args[0],
                         ["powerprofilesctl", "set", "performance"])

    @patch.object(monitor, "power_profile_info", return_value={"powerProfile": "balanced"})
    @patch.object(monitor.shutil, "which", return_value=None)
    def test_power_profile_set_needs_the_daemon(self, which, info):
        with self.assertRaises(RuntimeError):
            monitor.power_profile_set("performance")

    @patch.object(monitor, "run", return_value="4242\n")
    @patch.object(monitor.subprocess, "Popen")
    def test_lock_does_not_stack_a_second_locker(self, popen, mocked):
        monitor.lock_session()
        popen.assert_not_called()

    @patch.object(monitor, "run", return_value="")
    @patch.object(monitor.shutil, "which", return_value="/usr/bin/hyprlock")
    @patch.object(monitor.subprocess, "Popen")
    def test_lock_starts_hyprlock_detached(self, popen, which, mocked):
        monitor.lock_session()
        self.assertEqual(popen.call_args.args[0], ["hyprlock"])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    @patch.object(monitor, "run", return_value="")
    @patch.object(monitor.shutil, "which",
                  side_effect=lambda tool: None if tool == "hyprlock" else "/usr/bin/" + tool)
    @patch.object(monitor.subprocess, "run")
    def test_lock_falls_back_to_logind(self, executed, which, mocked):
        executed.return_value.returncode = 0
        monitor.lock_session()
        self.assertEqual(executed.call_args.args[0], ["loginctl", "lock-session"])

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/hyprctl")
    @patch.object(monitor.subprocess, "run")
    def test_logout_uses_the_dispatcher_the_compositor_accepts(self, executed, which):
        executed.return_value.returncode = 0
        monitor.logout_session()
        self.assertEqual(executed.call_args.args[0], ["hyprctl", "dispatch", "hl.dsp.exit()"])

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/hyprctl")
    @patch.object(monitor.subprocess, "run")
    def test_logout_retries_with_the_legacy_dispatcher(self, executed, which):
        legacy = type("Result", (), {"returncode": 0})()
        refused = type("Result", (), {"returncode": 7})()
        executed.side_effect = [refused, legacy]
        monitor.logout_session()
        self.assertEqual([call.args[0] for call in executed.call_args_list],
                         [["hyprctl", "dispatch", "hl.dsp.exit()"],
                          ["hyprctl", "dispatch", "exit"]])

    @patch.dict(monitor.os.environ, {"XDG_SESSION_ID": "3"})
    @patch.object(monitor.shutil, "which", return_value="/usr/bin/hyprctl")
    @patch.object(monitor.subprocess, "run")
    def test_logout_ends_the_session_when_dispatchers_fail(self, executed, which):
        refused = type("Result", (), {"returncode": 7})()
        executed.side_effect = [refused, refused, type("Result", (), {"returncode": 0})()]
        monitor.logout_session()
        self.assertEqual(executed.call_args.args[0],
                         ["loginctl", "terminate-session", "3"])

    def test_session_commands_use_logind(self):
        self.assertEqual(monitor.SESSION_COMMANDS["session-suspend"], ["systemctl", "suspend"])
        self.assertEqual(monitor.SESSION_COMMANDS["session-restart"], ["systemctl", "reboot"])
        self.assertEqual(monitor.SESSION_COMMANDS["session-shutdown"], ["systemctl", "poweroff"])

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/wpctl")
    @patch.object(monitor, "run")
    def test_output_devices_use_wpctl(self, mocked, which):
        listings = {
            ("list", "audio", "sinks"): (
                "84\talsa_output.speaker\taudio/sink\t \n"
                "145\tbluez_output.airpods\taudio/sink\t*\n"),
            ("inspect", "84"): '  * node.description = "Speaker"\n',
            ("inspect", "145"): '  * node.nick = "AirPods"\n',
        }
        mocked.side_effect = lambda args, timeout=2: listings[tuple(args[1:])]
        self.assertEqual(monitor.audio_sinks(cache={}), [
            {"id": 84, "name": "alsa_output.speaker", "description": "Speaker", "default": False},
            {"id": 145, "name": "bluez_output.airpods", "description": "AirPods", "default": True},
        ])

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/wpctl")
    @patch.object(monitor, "run")
    def test_output_devices_are_inspected_once(self, mocked, which):
        mocked.side_effect = lambda args, timeout=2: (
            "84\talsa_output.speaker\taudio/sink\t*\n" if args[1] == "list"
            else '  * node.description = "Speaker"\n')
        cache = {}
        monitor.audio_sinks(cache)
        monitor.audio_sinks(cache)
        self.assertEqual([call.args[0][1] for call in mocked.call_args_list],
                         ["list", "inspect", "list"])

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/wpctl")
    @patch.object(monitor.subprocess, "run")
    def test_choosing_an_output_device(self, executed, which):
        executed.return_value.returncode = 0
        monitor.audio_sink_set(145)
        self.assertEqual(executed.call_args.args[0], ["wpctl", "set-default", "145"])

    def test_airplane_mode_needs_every_radio_off(self):
        wifi_on = {"wifiPresent": True, "wifiEnabled": True}
        wifi_off = {"wifiPresent": True, "wifiEnabled": False}
        bluetooth_on = {"bluetoothPresent": True, "bluetoothEnabled": True}
        bluetooth_off = {"bluetoothPresent": True, "bluetoothEnabled": False}
        absent = {"bluetoothPresent": False, "bluetoothEnabled": False}
        self.assertFalse(monitor.airplane_active(wifi_on, bluetooth_on))
        self.assertFalse(monitor.airplane_active(wifi_off, bluetooth_on))
        self.assertTrue(monitor.airplane_active(wifi_off, bluetooth_off))
        self.assertTrue(monitor.airplane_active(wifi_off, absent))
        self.assertFalse(monitor.airplane_active(
            {"wifiPresent": False, "wifiEnabled": False}, absent))

    @patch.object(monitor, "bluetooth_set")
    @patch.object(monitor, "wifi_set")
    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": True, "bluetoothEnabled": True})
    @patch.object(monitor, "wifi_info",
                  return_value={"wifiPresent": True, "wifiEnabled": True})
    def test_airplane_mode_switches_both_radios(self, wifi_info, bluetooth_info,
                                                wifi_set, bluetooth_set):
        monitor.airplane_set(True)
        wifi_set.assert_called_once_with(False)
        bluetooth_set.assert_called_once_with(False)

    @patch.object(monitor, "bluetooth_set")
    @patch.object(monitor, "wifi_set")
    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": True, "bluetoothEnabled": False})
    @patch.object(monitor, "wifi_info",
                  return_value={"wifiPresent": True, "wifiEnabled": False})
    def test_leaving_airplane_mode_restores_both_radios(self, wifi_info, bluetooth_info,
                                                       wifi_set, bluetooth_set):
        monitor.airplane_set(False)
        wifi_set.assert_called_once_with(True)
        bluetooth_set.assert_called_once_with(True)

    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": False, "bluetoothEnabled": False})
    @patch.object(monitor, "wifi_info",
                  return_value={"wifiPresent": False, "wifiEnabled": False})
    def test_airplane_mode_needs_a_radio(self, wifi_info, bluetooth_info):
        with self.assertRaises(RuntimeError):
            monitor.airplane_set(False)

    @patch.object(monitor, "notify")
    @patch.object(monitor, "airplane_set")
    @patch.object(monitor, "airplane_active", return_value=True)
    @patch.object(monitor, "wifi_info", return_value={"wifiPresent": True, "wifiEnabled": False})
    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": True, "bluetoothEnabled": False})
    def test_airplane_toggle_leaves_airplane_mode(self, bluetooth_info, wifi_info,
                                                  active, airplane_set, notify):
        monitor.control("airplane-toggle", None, "")
        airplane_set.assert_called_once_with(False)

    @patch.object(monitor, "wifi_set")
    @patch.object(monitor, "wifi_info", return_value={"wifiPresent": True, "wifiEnabled": True})
    def test_wifi_toggle_turns_the_radio_off(self, wifi_info, wifi_set):
        monitor.control("wifi-toggle", None, "")
        wifi_set.assert_called_once_with(False)

    @patch.object(monitor, "bluetooth_set")
    @patch.object(monitor, "bluetooth_info",
                  return_value={"bluetoothPresent": True, "bluetoothEnabled": False})
    def test_bluetooth_toggle_turns_the_radio_on(self, bluetooth_info, bluetooth_set):
        monitor.control("bluetooth-toggle", None, "")
        bluetooth_set.assert_called_once_with(True)

    @patch.object(monitor, "audio_sink_set")
    def test_control_routes_output_choice(self, audio_sink_set):
        monitor.control("audio-sink-set", 145, "")
        audio_sink_set.assert_called_once_with(145)

    @patch.object(monitor, "power_profile_set")
    def test_control_routes_the_power_profile(self, power_profile_set):
        monitor.control("power-profile-set", "performance", "")
        power_profile_set.assert_called_once_with("performance")

    @patch.object(monitor, "execute")
    def test_control_routes_session_actions(self, execute):
        monitor.control("session-suspend", None, "")
        execute.assert_called_once_with(["systemctl", "suspend"])

    @patch.object(monitor, "lock_session")
    def test_control_routes_locking(self, lock_session):
        monitor.control("session-lock", None, "")
        lock_session.assert_called_once_with()

    @patch.object(monitor.shutil, "which", return_value="/usr/bin/wpctl")
    @patch.object(monitor.subprocess, "run")
    def test_volume_rejects_a_word(self, executed, which):
        with self.assertRaises(RuntimeError):
            monitor.control("volume-set", "loud", "")

    @patch.object(monitor, "audio_sink_set")
    def test_values_are_parsed_per_action(self, audio_sink_set):
        self.assertEqual(monitor.parse_value("50"), 50)
        self.assertEqual(monitor.parse_value("performance"), "performance")
        monitor.control("audio-sink-set", monitor.parse_value("145"), "")
        audio_sink_set.assert_called_once_with(145)

    @patch.object(monitor, "power_profile_info", return_value={"powerProfile": "performance"})
    def test_main_sets_the_power_profile(self, info):
        argv = ["monitor.py", "power-profile-set", "performance"]
        def fake_control(action, value, device):
            self.assertEqual((action, value), ("power-profile-set", "performance"))
        with patch.object(monitor, "control", side_effect=fake_control), \
             patch.object(monitor.sys, "argv", argv), \
             patch("builtins.print") as printed:
            self.assertEqual(monitor.main(), 0)
        self.assertEqual(printed.call_args.args[0],
                         '{"powerProfile": "performance"}')

    @patch.object(monitor, "audio_sinks", return_value=[])
    def test_main_chooses_an_output_device(self, sinks):
        argv = ["monitor.py", "audio-sink-set", "145"]
        with patch.object(monitor, "control") as control, \
             patch.object(monitor.sys, "argv", argv), \
             patch("builtins.print"):
            self.assertEqual(monitor.main(), 0)
        control.assert_called_once_with("audio-sink-set", 145, "")

    def test_main_prints_nothing_for_session_actions(self):
        argv = ["monitor.py", "session-suspend"]
        with patch.object(monitor, "control"), \
             patch.object(monitor.sys, "argv", argv), \
             patch("builtins.print") as printed:
            self.assertEqual(monitor.main(), 0)
        printed.assert_not_called()

    @patch.object(monitor, "run", return_value="")
    def test_unavailable_controls(self, mocked):
        self.assertIsNone(monitor.volume_info()["volume"])
        self.assertIsNone(monitor.brightness_info()["brightness"])


if __name__ == "__main__":
    unittest.main()
