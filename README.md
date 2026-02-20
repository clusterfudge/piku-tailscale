# piku-tailscale

A piku server-side plugin that automatically exposes web apps via Tailscale Serve,
giving each app a path-based HTTPS URL with valid TLS certificates on your tailnet.

When you deploy a piku app with a web worker, piku-tailscale registers it with
tailscale serve so it is accessible at:

    https://<hostname>.<tailnet>.ts.net/<app-name>/

Features:
- Valid TLS certificates provisioned automatically by Tailscale via Let's Encrypt
- No root CA distribution needed, works on every device on your tailnet
- Survives reboots since tailscale serve config persists in tailscaled state
- Auto-syncs on deploy via a systemd path watcher

## Requirements

- Tailscale v1.86.0+ installed on the piku host
- piku installed and configured

## Installation

On each piku host, clone and run the installer:

    git clone https://github.com/clusterfudge/piku-tailscale.git /tmp/piku-tailscale
    /tmp/piku-tailscale/install.sh

The installer will:
1. Copy the plugin to ~/.piku/plugins/piku_tailscale/
2. Install a systemd path watcher that auto-syncs on deploy
3. Run an initial sync

## Usage

After installation, deploys automatically update Tailscale Serve mappings.
You can also manage them manually:

    piku tailscale:sync       # Sync all web apps (auto-runs on deploy)
    piku tailscale:status     # Show current Tailscale Serve status
    piku tailscale:setup APP  # Manually register a single app
    piku tailscale:remove APP # Remove a single app

## How it works

1. On deploy, piku writes new uwsgi .ini files to ~/.piku/uwsgi-enabled/
2. systemd detects the change via piku-tailscale.path watcher
3. Sync runs: reads each app's LIVE_ENV to find its PORT, then calls
   tailscale serve --bg --set-path /app http://127.0.0.1:port
4. Stale routes are removed for apps that no longer have web workers

The Tailscale Serve config persists across host reboots.

## Uninstalling

    piku tailscale:uninstall
