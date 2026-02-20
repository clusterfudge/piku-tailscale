#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIKU_HOME="${PIKU_HOME:-$HOME/.piku}"
PLUGIN_DIR="$PIKU_HOME/plugins/piku_tailscale"

echo "==> piku-tailscale installer"

if ! command -v tailscale &>/dev/null; then
    echo "Error: tailscale CLI not found"
    exit 1
fi
echo "    Tailscale: $(tailscale version | head -1)"

if [ ! -d "$PIKU_HOME" ]; then
    echo "Error: piku not found at $PIKU_HOME"
    exit 1
fi
echo "    Piku home: $PIKU_HOME"

echo "==> Installing plugin"
mkdir -p "$PLUGIN_DIR"
cp "$SCRIPT_DIR/piku_tailscale/__init__.py" "$PLUGIN_DIR/__init__.py"
echo "    Installed to $PLUGIN_DIR"

echo "==> Generating systemd units"
PIKU_USER=$(whoami)
PIKU_PY="$HOME/piku.py"
UNIT_DIR="/tmp/piku-tailscale-units"
mkdir -p "$UNIT_DIR"

cat > "$UNIT_DIR/piku-tailscale.path" << UNITEOF
[Unit]
Description=Watch piku uwsgi-enabled for deploy changes

[Path]
PathChanged=$PIKU_HOME/uwsgi-enabled

[Install]
WantedBy=multi-user.target
UNITEOF

cat > "$UNIT_DIR/piku-tailscale.service" << UNITEOF
[Unit]
Description=Sync piku apps with tailscale serve
After=tailscaled.service

[Service]
Type=oneshot
User=$PIKU_USER
ExecStartPre=/bin/sleep 2
ExecStart=$PIKU_PY tailscale:sync
Environment=PIKU_HOME=$PIKU_HOME
UNITEOF

echo "    Units written to $UNIT_DIR/"
echo "    To enable, an admin should run:"
echo ""
echo "      install -m 644 $UNIT_DIR/piku-tailscale.path /etc/systemd/system/"
echo "      install -m 644 $UNIT_DIR/piku-tailscale.service /etc/systemd/system/"
echo "      systemctl daemon-reload"
echo "      systemctl enable --now piku-tailscale.path"

echo ""
echo "==> Running initial sync"
if [ -f "$PIKU_PY" ]; then
    python3 "$PIKU_PY" tailscale:sync
else
    echo "    Run piku tailscale:sync manually"
fi

echo "==> Done!"
