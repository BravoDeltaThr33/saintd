#!/usr/bin/env bash
# Install (or upgrade) Saint Directory (saintd) for the current user, on Linux or macOS.
# Your directory, settings, saved saints and downloaded voices are kept.
#   ./install.sh              installs with pipx when you have it, otherwise into a private environment,
#                             then offers the extras saintd uses that are missing (w3m for web pages, ...)
#   ./install.sh --no-pipx    always installs into the private environment
#   ./install.sh --extras     installs the missing extras without asking (with sudo)
#   ./install.sh --no-extras  leaves the extras out
set -euo pipefail
cd "$(dirname "$0")"

USE_PIPX=1
EXTRAS=ask
for arg in "$@"; do
    case "$arg" in
        --no-pipx) USE_PIPX=0 ;;
        --extras) EXTRAS=yes ;;
        --no-extras) EXTRAS=no ;;
        -h|--help) sed -n '2,/^set /{/^#/s/^# \{0,1\}//p;}' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg (see ./install.sh --help)" >&2; exit 2 ;;
    esac
done

MACOS=0
[ "$(uname -s)" = "Darwin" ] && MACOS=1
if [ "$MACOS" = 1 ]; then
    GET_PYTHON="brew install python  (or the installer from python.org)"
else
    GET_PYTHON="sudo apt install python3 python3-venv"
fi

# Python 3.10 or newer: python3, or a newer python3.x when python3 is older (macOS's own is 3.9)
PY=""
for cand in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
    if command -v "$cand" >/dev/null 2>&1 &&
        "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        PY="$(command -v "$cand")"
        break
    fi
done
if [ -z "$PY" ]; then
    if command -v python3 >/dev/null 2>&1; then
        echo "Saint Directory needs Python 3.10 or newer (found $(python3 -V 2>&1)). Install it:  $GET_PYTHON" >&2
    else
        echo "Python 3 is required:  $GET_PYTHON" >&2
    fi
    exit 1
fi

# pip builds saintd inside this folder and leaves build/ behind. An old build/ would carry files that
# have since been removed from saintd into the new install, so start from a clean folder and tidy up after.
clean_build() { rm -rf build saint_directory.egg-info; }
clean_build
trap clean_build EXIT

PIPER_NOTE="Natural voices (Piper) could not be installed now; reading aloud uses your system voices.
You can add Piper later in Settings -> Voice & Reading aloud (Install Piper)."
PIPER_OK=1
VENV="$HOME/.local/share/saintd-venv"

if [ "$USE_PIPX" = 1 ] && command -v pipx >/dev/null 2>&1; then
    echo "Installing with pipx..."
    pipx install --force --python "$PY" .
    echo "Adding Piper for natural reading voices (about 60 MB)..."
    pipx inject --force saint-directory piper-tts >/dev/null 2>&1 || { echo "$PIPER_NOTE"; PIPER_OK=0; }
    BIN_DIR="${PIPX_BIN_DIR:-$HOME/.local/bin}"
    PATH_HINT="run  pipx ensurepath  and open a new terminal"
    # A copy installed earlier without pipx is no longer used: remove it and its link.
    if [ -f "$VENV/pyvenv.cfg" ]; then
        if [ "$(readlink "$HOME/.local/bin/saintd" 2>/dev/null)" = "$VENV/bin/saintd" ]; then
            rm -f "$HOME/.local/bin/saintd"
        fi
        rm -rf "$VENV"
        echo "Removed the earlier copy in $VENV (saintd is now installed with pipx)."
    fi
else
    echo "Installing into $VENV"
    if ! "$PY" -m venv "$VENV" 2>/dev/null; then
        if [ "$MACOS" = 1 ]; then
            echo "Could not create a virtual environment with $PY. Install Python:  $GET_PYTHON" >&2
        else
            echo "Could not create a virtual environment. Run:  sudo apt install python3-venv" >&2
        fi
        exit 1
    fi
    "$VENV/bin/python" -m pip install --quiet --upgrade pip
    "$VENV/bin/python" -m pip install --quiet .
    echo "Adding Piper for natural reading voices (about 60 MB)..."
    "$VENV/bin/python" -m pip install --quiet piper-tts >/dev/null 2>&1 || { echo "$PIPER_NOTE"; PIPER_OK=0; }
    BIN_DIR="$HOME/.local/bin"
    if [ "$MACOS" = 1 ]; then
        PATH_HINT="run  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc  and open a new terminal"
    else
        PATH_HINT="log out and back in, then open a new terminal"
    fi
    mkdir -p "$BIN_DIR"
    ln -sf "$VENV/bin/saintd" "$BIN_DIR/saintd"
fi

START="saintd"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) START="$BIN_DIR/saintd"
       echo "Note: $BIN_DIR is not on your PATH yet. To start saintd by name, $PATH_HINT." ;;
esac

# ---------------------------------------------------------------- extras
# What saintd uses besides itself, from your system's own packages, when it is missing: w3m (web
# pages in a window inside saintd, where saintd draws their pictures) and its picture add-on (for
# w3m on its own), an audio player for the reading voices, tkinter for saintd --window, and a
# system voice when Piper could not be added.
have() { command -v "$1" >/dev/null 2>&1; }
PM=""
if [ "$MACOS" = 1 ]; then
    have brew && PM=brew
else
    for pm in apt-get dnf pacman zypper; do
        if have "$pm"; then PM=$pm; break; fi
    done
fi
pkg() {     # the package's name for this package manager: pkg <apt> <dnf> <pacman> <zypper> <brew> ("-": none)
    if [ "$MACOS" = 1 ]; then echo "$5"; return; fi
    case "$PM" in
        dnf) echo "$2" ;; pacman) echo "$3" ;; zypper) echo "$4" ;;
        *) echo "$1" ;;             # apt-get, and the names to look for elsewhere
    esac
}
PKGS=""
WHY=""
offer() {   # offer "<what it is for>" <packages...>
    local why="$1" list="" p
    shift
    for p in "$@"; do
        if [ "$p" != "-" ] && [ -n "$p" ]; then list="$list $p"; fi
    done
    if [ -n "$list" ]; then
        PKGS="$PKGS$list"
        WHY="$WHY$(printf '  %-28s %s' "${list# }" "$why")"$'\n'
    fi
}
picture_addon() {
    local d
    if [ "$PM" = pacman ]; then pacman -Qq imlib2 >/dev/null 2>&1; return; fi   # Arch's w3m has it, drawing with imlib2
    for d in /usr/lib/w3m /usr/libexec/w3m /usr/lib64/w3m /usr/local/libexec/w3m /usr/local/lib/w3m; do
        if [ -x "$d/w3mimgdisplay" ]; then return 0; fi
    done
    return 1
}
have w3m || offer "web pages in a window inside saintd" "$(pkg w3m w3m w3m w3m w3m)"
picture_addon || offer "w3m's picture add-on (for w3m on its own)" "$(pkg w3m-img w3m-img imlib2 w3m-inline-image -)"
if [ "$MACOS" = 0 ] && ! have pw-play && ! have paplay && ! have aplay && ! have ffplay && ! have mpv; then
    offer "an audio player for the reading voices" "$(pkg pipewire-bin pipewire-utils pipewire pipewire-tools -)"
fi
if [ "$MACOS" = 0 ] && ! "$PY" -c 'import tkinter' >/dev/null 2>&1; then
    offer "saintd --window (saintd in a window of its own)" "$(pkg python3-tk python3-tkinter tk python3-tk -)"
fi
if [ "$PIPER_OK" = 0 ] && ! have espeak-ng && ! have espeak && ! have RHVoice-test && ! have pico2wave; then
    offer "a voice to read aloud with (Piper was not added)" "$(pkg espeak-ng espeak-ng espeak-ng espeak-ng espeak-ng)"
fi

if [ -n "$PKGS" ] && [ "$EXTRAS" != no ] && [ -z "$PM" ]; then
    echo
    if [ "$MACOS" = 1 ]; then
        echo "saintd can also use these (with Homebrew, from brew.sh:  brew install${PKGS}):"
    else
        echo "saintd can also use these (install them with your package manager):"
    fi
    printf '%s' "$WHY"
elif [ -n "$PKGS" ] && [ "$EXTRAS" != no ]; then
    PKGS="${PKGS# }"
    SUDO=""
    if [ "$PM" != brew ] && [ "$(id -u)" != 0 ]; then SUDO="sudo "; fi
    case "$PM" in
        apt-get) CMD="${SUDO}apt-get install -y $PKGS" ;;
        dnf) CMD="${SUDO}dnf install -y $PKGS" ;;
        pacman) CMD="${SUDO}pacman -S --needed --noconfirm $PKGS" ;;
        zypper) CMD="${SUDO}zypper --non-interactive install $PKGS" ;;
        brew) CMD="brew install $PKGS" ;;
    esac
    echo
    echo "saintd can also use these, which this computer does not have yet:"
    printf '%s' "$WHY"
    ANSWER=n
    if [ "$EXTRAS" = yes ]; then
        ANSWER=y
    elif [ -t 0 ]; then
        read -r -p "Install them now with  $CMD  ? [Y/n] " ANSWER || ANSWER=n
        ANSWER="${ANSWER:-y}"
    fi
    case "$ANSWER" in
        [Yy]*)
            if [ -n "$SUDO" ] && ! have sudo; then
                echo "sudo was not found: install them as root with  ${CMD#sudo }"
            elif [ "$PM" = apt-get ] && ! $CMD; then
                echo "Updating the package lists and trying again..."
                if ${SUDO}apt-get update && $CMD; then :; else
                    echo "They could not be installed now. saintd works without them; to add them later run:  $CMD"
                fi
            elif [ "$PM" != apt-get ] && ! $CMD; then
                echo "They could not be installed now. saintd works without them; to add them later run:  $CMD"
            fi ;;
        *) echo "Left out. saintd works without them; to add them later run:  $CMD" ;;
    esac
fi

echo
echo "Saint Directory is installed. Start it with:  $START"
echo "Press P on a saint to hear the life read aloud (Settings -> Voice & Reading aloud to choose a voice)."
