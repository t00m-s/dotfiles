#!/usr/bin/env bash
# HP Omen: Ryzen CPU, AMD integrated GPU, NVIDIA discrete GPU.
# Profile values are consumed by common.sh after this file is sourced.
PROFILE_HOSTNAME=poldo                                         # shuck: ignore=C001
PROFILE_PACKAGES=(nvidia-dkms nvidia-utils lib32-nvidia-utils) # shuck: ignore=C001
PROFILE_SERVICES=(nvidia-powerd)                               # shuck: ignore=C001

configure_profile() {
	sudo mkdir -p /etc/modprobe.d /etc/modules-load.d
	echo "ec_sys" | sudo tee /etc/modules-load.d/ec_sys.conf
	echo "options ec_sys write_support=1" | sudo tee /etc/modprobe.d/ec_sys.conf
	echo "blacklist nouveau" | sudo tee /etc/modprobe.d/nouveau.conf

	mic_config_dir="$SETUP_HOME/.config/wireplumber/wireplumber.conf.d"
	sudo -u "$SETUP_USER" mkdir -p "$mic_config_dir"
	sudo -u "$SETUP_USER" tee "$mic_config_dir/51-disable-stereo-mic.conf" <<EOF
monitor.alsa.rules = [
  {
    matches = [
      {
        node.name = "~alsa_input.*HiFi__Mic2__source"
      }
    ]
    actions = {
      update-props = {
        node.disabled = true
      }
    }
  }
]
EOF
	sudo tee /etc/udev/rules.d/99-gpu-dri.rules <<EOF
KERNEL=="card*", SUBSYSTEM=="drm", DRIVERS=="amdgpu", SYMLINK+="dri/amd-igpu"
KERNEL=="card*", SUBSYSTEM=="drm", DRIVERS=="nvidia", SYMLINK+="dri/nvidia-dgpu"
EOF
	swaync_dropin_dir="$SETUP_HOME/.config/systemd/user/swaync.service.d"
	sudo -u "$SETUP_USER" mkdir -p "$swaync_dropin_dir"
	# swaync is GTK4 and GSK prefers its Vulkan renderer, whose only installed
	# ICD is NVIDIA's, so it composited on the dGPU and kept it awake.
	sudo -u "$SETUP_USER" tee "$swaync_dropin_dir/override.conf" <<EOF
[Service]
# Force the GL renderer and pin EGL to Mesa, which follows the compositor's
# dmabuf-feedback advertisement of the AMD iGPU.
Environment=GSK_RENDERER=gl
Environment=__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
EOF

	sudo mkdir -p /etc/systemd/logind.conf.d
	sudo tee /etc/systemd/logind.conf.d/90-laptop.conf <<EOF
[Login]
HandleLidSwitch=suspend
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
EOF
}
