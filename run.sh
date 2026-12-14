#!/usr/bin/env bash
# SlashV - build, install, and demos (macOS / Linux)
# Usage: ./run.sh [--family AvantGarde|Adventor|All] [--verbose]

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info()  { echo -e "${BLUE}[info]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[ok]${NC}    $*"; }
log_warn()  { echo -e "${YELLOW}[warn]${NC}  $*"; }
log_error() { echo -e "${RED}[error]${NC} $*"; }

# Defaults
FAMILY="All"
VERBOSE=false

# Parse args
while [[ $# -gt 0 ]]; do
    case $1 in
        --family)
            FAMILY="$2"
            shift 2
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        -h|--help)
            echo "Usage: $0 [--family AvantGarde|Adventor|All] [--verbose]"
            exit 0
            ;;
        *)
            log_error "Unknown option: $1"
            echo "Usage: $0 [--family AvantGarde|Adventor|All] [--verbose]"
            exit 1
            ;;
    esac
done

# Find project root (directory of this script)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo "============================================================"
echo "  SlashV - build, install, and demos"
echo "============================================================"
echo

# Check for python3
if ! command -v python3 >/dev/null 2>&1; then
    log_error "Python 3 was not found on your PATH."
    log_error "Install Python 3.10+ and ensure 'python3' is on PATH."
    exit 1
fi

PYTHON="python3"
log_info "Using Python: $($PYTHON --version)"

# [1/3] Build fonts
echo
log_info "[1/3] Building fonts..."
echo
$PYTHON scripts/make_font.py
log_ok "Fonts built successfully."

# [2/3] Install fonts (macOS / Linux)
echo
log_info "[2/3] Installing fonts for current user..."
echo

OUT_DIR="$ROOT/fonts/output"

if [[ ! -d "$OUT_DIR" ]]; then
    log_error "Cannot find fonts/output/ folder. Build first with: $PYTHON scripts/make_font.py"
    exit 1
fi

# Determine font files to install based on family filter
declare -a FONT_FILES=()
case "$FAMILY" in
    All)
        FONT_FILES=(
            "AvantGardeSlashV-Book.ttf"
            "AvantGardeSlashV-Demi.ttf"
            "AvantGardeSlashV-DemiOblique.ttf"
            "AdventorSlashV-Regular.ttf"
            "AdventorSlashV-Bold.ttf"
            "AdventorSlashV-Italic.ttf"
            "AdventorSlashV-BoldItalic.ttf"
        )
        ;;
    AvantGarde)
        FONT_FILES=(
            "AvantGardeSlashV-Book.ttf"
            "AvantGardeSlashV-Demi.ttf"
            "AvantGardeSlashV-DemiOblique.ttf"
        )
        ;;
    Adventor)
        FONT_FILES=(
            "AdventorSlashV-Regular.ttf"
            "AdventorSlashV-Bold.ttf"
            "AdventorSlashV-Italic.ttf"
            "AdventorSlashV-BoldItalic.ttf"
        )
        ;;
    *)
        log_error "Invalid family: $FAMILY (must be All, AvantGarde, or Adventor)"
        exit 1
        ;;
esac

log_info "Family filter: $FAMILY"
log_info "Planning to install ${#FONT_FILES[@]} font file(s)."

# Detect OS and install accordingly
OS="$(uname -s)"
INSTALLED=0
FAILED=0

if [[ "$OS" == "Darwin" ]]; then
    # macOS: install to ~/Library/Fonts
    FONT_DIR="$HOME/Library/Fonts"
    mkdir -p "$FONT_DIR"
    log_info "Installing to: $FONT_DIR"

    for font in "${FONT_FILES[@]}"; do
        src="$OUT_DIR/$font"
        if [[ ! -f "$src" ]]; then
            log_warn "Missing $font - skipping"
            ((FAILED++))
            continue
        fi
        dst="$FONT_DIR/$font"
        cp -f "$src" "$dst"
        log_ok "Installed $font"
        ((INSTALLED++))
    done

elif [[ "$OS" == "Linux" ]]; then
    # Linux: install to ~/.local/share/fonts and run fc-cache
    FONT_DIR="$HOME/.local/share/fonts"
    mkdir -p "$FONT_DIR"
    log_info "Installing to: $FONT_DIR"

    for font in "${FONT_FILES[@]}"; do
        src="$OUT_DIR/$font"
        if [[ ! -f "$src" ]]; then
            log_warn "Missing $font - skipping"
            ((FAILED++))
            continue
        fi
        dst="$FONT_DIR/$font"
        cp -f "$src" "$dst"
        log_ok "Installed $font"
        ((INSTALLED++))
    done

    # Refresh font cache
    if command -v fc-cache >/dev/null 2>&1; then
        log_info "Refreshing font cache..."
        fc-cache -f "$FONT_DIR" >/dev/null 2>&1 || true
        log_ok "Font cache refreshed."
    else
        log_warn "fc-cache not found - font cache not refreshed. Run 'fc-cache -f' manually."
    fi

else
    log_warn "Unsupported OS: $OS - skipping font installation."
    log_warn "Fonts are available in: $OUT_DIR"
    FAILED=${#FONT_FILES[@]}
fi

# [3/3] Create preview images
echo
log_info "[3/3] Creating preview images..."
echo

run_demo() {
    local script="$1"
    local name="$2"
    log_info "  $name"
    if $PYTHON "scripts/$script"; then
        log_ok "  $name done"
    else
        log_error "  $name failed"
        ((FAILED++))
        return 1
    fi
}

run_demo "demo_avant_garde.py" "demo_avant_garde.py"
run_demo "demo_adventor.py" "demo_adventor.py"
run_demo "demo_compare.py" "demo_compare.py"
run_demo "preview.py" "preview.py"

# Summary
echo
echo "============================================================"
log_ok "You're all set."
echo "    Fonts:   fonts/output/  (also installed for this user)"
echo "    Previews: images/"
echo "    Families: AvantGarde SlashV, Adventor SlashV"
echo "============================================================"

if [[ $FAILED -gt 0 ]]; then
    log_error "Some steps had issues. Scroll up for details."
    exit 1
fi

exit 0