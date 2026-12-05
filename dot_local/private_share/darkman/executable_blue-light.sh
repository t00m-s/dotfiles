#!/usr/bin/env sh
set -eu

case "${1:-}" in
dark) temperature=3500 ;;
light) temperature=5500 ;;
*)
	echo "Usage: $0 dark|light" >&2
	exit 1
	;;
esac

# hyprsunset is managed by the systemd user service so it is restarted if it
# crashes and survives suspend/resume. Starting an already-active service is a
# no-op.
systemctl --user start hyprsunset.service >/dev/null 2>&1 || true

# Wait for the IPC socket (the service may have just started), then set the
# temperature. Sending the same value again also re-applies the CTM, which is
# needed after resume because Hyprland/Aquamarine resets it.
i=0
while ! hyprctl hyprsunset temperature "$temperature" >/dev/null 2>&1; do
	i=$((i + 1))
	if [ "$i" -ge 50 ]; then
		echo "hyprsunset is not responding" >&2
		exit 1
	fi
	sleep 0.1
done
