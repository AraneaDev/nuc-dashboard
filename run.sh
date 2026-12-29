#!/usr/bin/env bash
# Start the dashboard, and start it again when it asks for that. For a window on your desktop: ./run.sh --window
cd "$(dirname "$(readlink -f "$0")")" || exit 1

if [ ! -x venv/bin/python ]; then
    echo "The dashboard isn't installed yet. Run ./install.sh first." >&2
    exit 1
fi

# Through X11, also on a Wayland desktop: only there can a window cover the whole screen by itself
export DISPLAY="${DISPLAY:-:0}"
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

RESTART=75      # main.RESTART
while true; do
    venv/bin/python src/main.py "$@"
    code=$?
    [ "$code" -eq "$RESTART" ] || exit "$code"
    sleep 1
done
