#!/usr/bin/env sh
set -eu

# Switch swaync between the Tokyo Night light and dark stylesheets.
#
# darkman calls this with "dark" or "light" on every mode transition. With no
# argument it falls back to darkman's current mode, which is what the systemd
# drop-in uses as ExecStartPre so the correct stylesheet is on disk before
# swaync parses it.
mode=${1:-}
if [ -z "$mode" ]; then
	mode=$(darkman get 2>/dev/null || true)
	[ -n "$mode" ] || mode=dark
fi

case "$mode" in
dark) theme=tokyo-night-storm.css ;;
light) theme=tokyo-night-day.css ;;
*)
	echo "Usage: $0 [dark|light]" >&2
	exit 1
	;;
esac

config_home=${XDG_CONFIG_HOME:-"$HOME/.config"}
ln -sfn -- "theme/$theme" "$config_home/swaync/style.css"

# reload-css only matters when swaync is already running: on the ExecStartPre
# path it is not, and swapping the symlink is enough. The reload keeps the
# existing panel contents, so no restart is needed on a transition.
if pgrep -x swaync >/dev/null 2>&1; then
	swaync-client --reload-css >/dev/null 2>&1 || true
fi
