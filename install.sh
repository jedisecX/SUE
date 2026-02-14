#!/bin/bash
set -e

USER_NAME=$(whoami)
INSTALL_DIR="$(pwd)"

echo "[*] Installing system dependencies..."
sudo apt update
sudo apt install -y python3 python3-pip build-essential cmake

echo "[*] Installing Python packages..."
pip3 install -r requirements.txt

echo "[*] Creating plugin directory..."
mkdir -p ~/.sue_terminal/plugins

SERVICE_FILE="/etc/systemd/system/sue.service"

echo "[*] Creating systemd service at $SERVICE_FILE"
sudo bash -c "cat > $SERVICE_FILE" <<EOF
[Unit]
Description=SUE Terminal v5.0 - Plugin Extension System
After=network.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$INSTALL_DIR
ExecStart=/usr/bin/python3 $INSTALL_DIR/sue.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

echo "[*] Reloading systemd..."
sudo systemctl daemon-reload

echo "[*] Enabling SUE to start at boot..."
sudo systemctl enable sue.service

echo "[*] Starting SUE now..."
sudo systemctl start sue.service

echo "--------------------------------------------------"
echo " SUE Terminal v5.0 is installed."
echo " Plugin directory: ~/.sue_terminal/plugins/"
echo " Logs: ~/.sue_terminal/logs/"
echo " To run manually: python3 $INSTALL_DIR/sue.py"
echo " To restart: sudo systemctl restart sue"
echo "--------------------------------------------------"
