#!/bin/bash

# =====================================================================
# DirCrawler Installer
# =====================================================================

set -e # Exit immediately if a command exits with a non-zero status

echo "[*] Initializing DirCrawler installation..."

# 1. Check Python version
if ! command -v python3 &> /dev/null; then
    echo "[!] Error: python3 is not installed. Please install Python 3.9+."
    exit 1
fi

# 2. Create Virtual Environment
echo "[*] Creating isolated virtual environment..."
python3 -m venv venv

# 3. Activate and install dependencies
echo "[*] Installing Python dependencies..."
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# 4. Install Playwright Browsers (Crucial for Linux)
echo "[*] Installing Playwright Chromium browser and system dependencies..."
playwright install chromium
playwright install-deps chromium

# 5. Make main.py executable
chmod +x main.py

# 6. Create the Global Bin Wrapper
echo "[*] Embedding 'dircrawler' into your system PATH..."

# Get absolute paths
INSTALL_DIR=$(pwd)
VENV_PYTHON="$INSTALL_DIR/venv/bin/python"
MAIN_SCRIPT="$INSTALL_DIR/main.py"

# Determine bin directory (prefer ~/.local/bin to avoid sudo, fallback to /usr/local/bin)
BIN_DIR="$HOME/.local/bin"
if [ ! -d "$BIN_DIR" ]; then
    mkdir -p "$BIN_DIR"
fi

# Create the wrapper script
WRAPPER_PATH="$BIN_DIR/dircrawler"
cat <<EOF > "$WRAPPER_PATH"
#!/bin/bash
# DirCrawler Wrapper Script
# This routes the global 'dircrawler' command to the isolated virtual environment.
exec "$VENV_PYTHON" "$MAIN_SCRIPT" "\$@"
EOF

chmod +x "$WRAPPER_PATH"

# 7. Check if BIN_DIR is in PATH
if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
    echo ""
    echo "[!] Warning: $BIN_DIR is not in your PATH."
    echo "    To use the 'dircrawler' command globally, add this to your ~/.bashrc or ~/.zshrc:"
    echo "    export PATH=\"$BIN_DIR:\$PATH\""
    echo "    Then run: source ~/.bashrc"
    echo ""
fi

echo "[+] Installation complete!"
echo "[+] You can now run the tool globally by typing: dircrawler -u https://target.com"
