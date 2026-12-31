#!/usr/bin/env bash
# Install the dashboard for this user, or bring an installed one up to date. Safe to run again.
#
#   wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash
#                             fetches the program into ~/nuc-dashboard (or NUCDASH_DIR) first, or updates it there
#   ./install.sh              everything it needs, the phone app's certificate, and starting by itself
#   ./install.sh --no-start   the same, without starting it by itself
#   ./install.sh --remove     no longer start it by itself; your data stays
set -euo pipefail
UNIT="dashboard.service"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
DATA="${NUCDASH_HOME:-$HOME/.nuc-dashboard}"
PACKAGES=(python3-venv libglib2.0-bin libgssapi-krb5-2 libwayland-cursor0 libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0
          libxcb-icccm4 libxcb-keysyms1 libxcb-shape0
          libxcb-xinerama0 libdbus-1-3 libfontconfig1 libpulse0 iputils-ping iproute2 openssl)

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
fail() { printf '%s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "Run this as the user the screen belongs to, not as root. It asks for sudo where it needs it."

# Without the rest of the program beside it, this came straight from the internet
SELF="${BASH_SOURCE[0]:-}"
HERE=""
[ -z "$SELF" ] || HERE="$(dirname "$(readlink -f "$SELF")")"
if [ -z "$HERE" ] || [ ! -f "$HERE/src/main.py" ]; then
    TO="${NUCDASH_DIR:-$HOME/nuc-dashboard}"
    if ! command -v git >/dev/null; then
        command -v apt-get >/dev/null || fail "Install git first."
        say "Installing git"
        sudo apt-get update -qq </dev/null
        sudo apt-get install -y git </dev/null
    fi
    if [ -d "$TO/.git" ] && [ -f "$TO/src/main.py" ]; then
        say "Updating $TO"
        git -C "$TO" pull --ff-only || fail "That didn't work. Look in $TO; nothing was changed."
    elif [ -e "$TO" ]; then
        fail "$TO is there already and isn't the dashboard. Choose another folder with NUCDASH_DIR."
    else
        say "Fetching the dashboard into $TO"
        git clone --quiet "${NUCDASH_REPO:-https://github.com/AraneaDev/nuc-dashboard.git}" "$TO"
    fi
    exec "$TO/install.sh" "$@" </dev/null
fi
cd "$HERE"

START=yes
case "${1:-}" in
    "") ;;
    --no-start) START=no ;;
    --remove)
        systemctl --user disable --now "$UNIT" 2>/dev/null || true
        rm -f "$UNITS/$UNIT"
        systemctl --user daemon-reload || true
        say "The dashboard no longer starts by itself."
        echo "The program is still in $HERE, and your settings and history in $DATA. Delete both to remove everything."
        exit 0 ;;
    -h|--help) sed -n '2,8s/^# \{0,1\}//p' "$0"; exit 0 ;;
    *) fail "There is no option $1. Try ./install.sh --help" ;;
esac

if command -v apt-get >/dev/null; then
    missing=()
    for package in "${PACKAGES[@]}"; do
        dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q "ok installed" || missing+=("$package")
    done
    if [ "${#missing[@]}" -gt 0 ]; then
        say "Installing system packages: ${missing[*]}"
        sudo apt-get update -qq
        sudo apt-get install -y "${missing[@]}"
    fi
else
    say "This system has no apt."
    echo "Install the counterparts of these packages yourself if something is missing: ${PACKAGES[*]}"
fi

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail "Python 3.11 or newer is needed; this is $(python3 --version)."

say "Installing the Python packages"
[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/python -m pip install --quiet --upgrade pip
venv/bin/python -m pip install --quiet -r requirements.txt

if [ ! -f "$DATA/certs/cert.pem" ]; then
    say "Making a certificate for the phone app"
    scripts/make-certs.sh || echo "That didn't work. The dashboard runs without a phone app; try scripts/make-certs.sh later."
fi

if [ "$START" = yes ]; then
    say "Starting by itself, now and after every login"
    mkdir -p "$UNITS"
    # % means something to systemd, and & and | to sed
    where="$(printf '%s' "$HERE" | sed 's/%/%%/g; s/[&|\\]/\\&/g')"
    sed "s|@HERE@|$where|" dashboard.service > "$UNITS/$UNIT.new"
    mv "$UNITS/$UNIT.new" "$UNITS/$UNIT"
    systemctl --user daemon-reload
    systemctl --user enable --quiet "$UNIT"
    systemctl --user restart "$UNIT"
fi

say "Ready"
if [ "$START" = yes ]; then
    echo "The dashboard is on the screen. See how it does:  systemctl --user status $UNIT"
else
    echo "Start it with ./run.sh, or in a window with ./run.sh --window"
fi
id -nG | tr ' ' '\n' | grep -qx docker || ! command -v docker >/dev/null \
    || echo "To see your containers: sudo usermod -aG docker $USER, then restart the machine."
sudo -n true 2>/dev/null \
    || echo "Rebooting and installing updates from the screen need sudo without a password. docs/help/permissions.md says how, and what it means."
