#!/bin/bash
set -e
set -o pipefail

# Ensure we run relative to the script directory
cd "$(dirname "$0")"

echo "=== Starting AgentOS Hardened Installation ==="

# 1. Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$NAME
else
    OS=$(uname -s)
fi

echo "[*] Detected OS: $OS"

# 2. Install Tailscale & Bubblewrap
echo "[*] Installing bubblewrap and system packages..."
if [[ "$OS" == *"Ubuntu"* || "$OS" == *"Debian"* || "$OS" == *"Mint"* || "$OS" == *"Pop"* ]]; then
    sudo apt update
    sudo apt install -y bubblewrap python3-pip python3-venv curl
    
    # Check if tailscale is present, if not, use the official tailscale installer
    if ! command -v tailscale &> /dev/null; then
        echo "[*] Tailscale not found. Installing via official script..."
        curl -fsSL https://tailscale.com/install.sh | sh
    else
        echo "[+] Tailscale already installed."
    fi
else
    echo "[!] Non-Debian/Ubuntu system. Please install 'bubblewrap' and 'tailscale' manually."
fi

# 3. Configure AppArmor exception (Ubuntu 24.04+ / Debian userns restriction)
USERNS_RESTRICTED=$(sysctl -n kernel.apparmor_restrict_unprivileged_userns 2>/dev/null || echo "0")
if [ "$USERNS_RESTRICTED" = "1" ]; then
    echo "[*] Unprivileged user namespace restrictions active. Deploying AppArmor profile exception for bubblewrap..."
    if [ -f sandbox_memory/usr.bin.bwrap ]; then
        sudo cp sandbox_memory/usr.bin.bwrap /etc/apparmor.d/
        # Check if apparmor service is running before attempting reload
        if systemctl is-active --quiet apparmor 2>/dev/null; then
            sudo systemctl reload apparmor || echo "[!] Failed to reload AppArmor. Please reload manually."
            echo "[+] AppArmor exception deployed and reloaded."
        else
            echo "[*] AppArmor service not running. Exception file copied but not reloaded."
        fi
    else
        echo "[!] AppArmor profile template not found in sandbox_memory/usr.bin.bwrap."
    fi
fi

# 4. Setup Python Virtual Environment and Install Requirements
echo "[*] Setting up Python virtual environment..."
python3 -m venv venv
echo "[*] Installing Python dependencies from requirements.txt..."
if [ -f requirements.txt ]; then
    venv/bin/pip install --upgrade pip
    venv/bin/pip install -r requirements.txt
    # Install playwright browser binaries
    venv/bin/playwright install chromium --with-deps || echo "[!] Playwright browser install failed. Browsing features may fail."
    echo "[+] Dependencies installed successfully in virtual environment."
else
    echo "[!] requirements.txt not found. Skipping pip install."
fi

# 5. Enable user session lingering (critical for persistent user services)
echo "[*] Enabling user lingering to persist background services..."
sudo loginctl enable-linger "$USER" || echo "[!] Could not enable lingering. User services will stop on logout."

# 6. Compile and Deploy systemd User Services from templates
echo "[*] Compiling and deploying systemd user services..."
INSTALL_DIR=$(pwd)
PYTHON_EXEC="$INSTALL_DIR/venv/bin/python3"
mkdir -p ~/.config/systemd/user/

# Safely compile templates
if [ -d services ] && ls services/*.service.template &>/dev/null; then
    for t_file in services/*.service.template; do
        s_name=$(basename "$t_file" .template)
        dest_path="$HOME/.config/systemd/user/$s_name"
        echo "    - Generating $s_name..."
        sed -e "s|{{INSTALL_DIR}}|$INSTALL_DIR|g" \
            -e "s|{{PYTHON_EXEC}}|$PYTHON_EXEC|g" \
            "$t_file" > "$dest_path"
    done
    
    # Reload and start user services, checking connection success correctly
    if systemctl --user daemon-reload && systemctl --user enable --now agyd.service agy-web.service agent-web-server.service; then
        echo "[+] Systemd user services compiled and activated."
    else
        echo "[!] Failed to connect to user dbus. If running over a headless SSH session, run:"
        echo "    export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/\$(id -u)/bus"
        echo "    and then run: systemctl --user enable --now agyd.service agy-web.service agent-web-server.service"
    fi
else
    echo "[!] No .service.template files found in 'services/'. Skipping."
fi

# 7. Setup Local Env File Template
echo "[*] Configuring local secrets environment..."
mkdir -p ~/.agy/core/
ENV_PATH="$HOME/.agy/core/.env"
if [ ! -f "$ENV_PATH" ]; then
    touch "$ENV_PATH"
    cat <<EOT >> "$ENV_PATH"
GEMINI_API_KEY=your_gemini_key_here
ANTHROPIC_API_KEY=your_anthropic_key_here
PERPLEXITY_API_KEY=your_perplexity_key_here
GOOGLE_API_KEY=your_google_key_here
XAI_API_KEY=your_xai_key_here
MISTRAL_API_KEY=your_mistral_key_here
EOT
    echo "[+] Created credential template at $ENV_PATH. Please fill in your API keys."
else
    echo "[*] Existing environment file found at $ENV_PATH. Leaving untouched."
fi

echo "=== AgentOS Installation Completed Successfully! ==="
echo "Next step: Add your API keys to $ENV_PATH to start running."
