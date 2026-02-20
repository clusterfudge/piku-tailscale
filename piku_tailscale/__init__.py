"""
piku-tailscale: Tailscale Serve integration for piku

Automatically registers piku web apps with tailscale serve,
providing path-based HTTPS access with valid TLS certificates.

Each web app gets a route like:
    https://<hostname>.<tailnet>.ts.net/<app-name>/
"""

import json
import os
import subprocess
import sys
from glob import glob
from os.path import exists, join

import click

PIKU_HOME = os.environ.get("PIKU_HOME", os.path.expanduser("~/.piku"))
UWSGI_ENABLED = join(PIKU_HOME, "uwsgi-enabled")
ENV_ROOT = join(PIKU_HOME, "envs")
APP_ROOT = join(PIKU_HOME, "apps")


def _run_tailscale(args, capture=True):
    """Run a tailscale CLI command."""
    cmd = ["tailscale"] + args
    try:
        if capture:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return result.returncode, result.stdout.strip(), result.stderr.strip()
        else:
            result = subprocess.run(cmd, timeout=30)
            return result.returncode, "", ""
    except FileNotFoundError:
        click.echo("-----> Error: tailscale CLI not found", err=True)
        return 1, "", "tailscale not found"
    except subprocess.TimeoutExpired:
        click.echo("-----> Error: tailscale command timed out", err=True)
        return 1, "", "timeout"


def _get_serve_config():
    """Get the current tailscale serve configuration."""
    rc, stdout, _ = _run_tailscale(["serve", "status", "--json"])
    if rc != 0 or not stdout:
        return {}
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        return {}


def _get_served_paths(config):
    """Extract the set of currently served paths from tailscale serve config."""
    paths = {}
    # The serve config JSON has a "Web" key with hostname:port entries,
    # each containing "Handlers" with path keys
    web = config.get("Web", {})
    for host_port, handler_config in web.items():
        handlers = handler_config.get("Handlers", {})
        for path, target in handlers.items():
            proxy = target.get("Proxy", "")
            paths[path] = proxy
    return paths


def _get_web_apps():
    """Discover all piku apps that have web workers and their ports.

    Returns dict of {app_name: port} for apps with web workers.
    """
    apps = {}

    # Find apps with web workers by checking uwsgi-enabled for *_web.*.ini files
    web_inis = glob(join(UWSGI_ENABLED, "*_web.*.ini"))
    app_names = set()
    for ini_path in web_inis:
        # Extract app name: "myapp_web.1.ini" -> "myapp"
        basename = os.path.basename(ini_path)
        # Handle app names that contain underscores by splitting on _web.
        parts = basename.rsplit("_web.", 1)
        if len(parts) == 2:
            app_names.add(parts[0])

    # Read each app's LIVE_ENV for the PORT
    for app in sorted(app_names):
        live_env = join(ENV_ROOT, app, "LIVE_ENV")
        if not exists(live_env):
            continue

        port = None
        with open(live_env) as f:
            for line in f:
                line = line.strip()
                if line.startswith("PORT="):
                    port = line.split("=", 1)[1]
                    break

        if port:
            apps[app] = port

    return apps


def _setup_app(app, port):
    """Register a single app with tailscale serve."""
    path = "/{}/".format(app)
    target = "http://127.0.0.1:{}".format(port)

    click.echo("-----> Setting up tailscale serve: {} -> {}".format(path, target))
    rc, _, stderr = _run_tailscale([
        "serve", "--bg", "--set-path", path, target
    ])
    if rc != 0:
        click.echo("-----> Error: {}".format(stderr), err=True)
        return False
    return True


def _remove_path(path):
    """Remove a path from tailscale serve."""
    click.echo("-----> Removing tailscale serve path: {}".format(path))
    rc, _, stderr = _run_tailscale([
        "serve", "--set-path", path, "off"
    ])
    if rc != 0:
        click.echo("-----> Error: {}".format(stderr), err=True)
        return False
    return True


@click.group()
def cli():
    """Tailscale Serve integration for piku."""
    pass


@cli.command("tailscale:sync")
def cmd_sync():
    """Sync all web apps with tailscale serve.

    Discovers all piku apps with web workers, registers them with
    tailscale serve, and removes stale routes for apps that no longer
    have web workers.
    """
    web_apps = _get_web_apps()
    config = _get_serve_config()
    current_paths = _get_served_paths(config)

    if not web_apps and not current_paths:
        click.echo("-----> No web apps found, nothing to sync")
        return

    # Build the set of desired paths
    desired_paths = {}
    for app, port in web_apps.items():
        path = "/{}/".format(app)
        target = "http://127.0.0.1:{}".format(port)
        desired_paths[path] = target

    # Add/update paths
    changed = False
    for path, target in sorted(desired_paths.items()):
        if current_paths.get(path) != target:
            app = path.strip("/")
            port = target.rsplit(":", 1)[1]
            if _setup_app(app, port):
                changed = True
        else:
            app = path.strip("/")
            click.echo("-----> {} already up to date".format(app))

    # Remove stale paths (only paths that look like piku app routes)
    for path in sorted(current_paths):
        if path not in desired_paths:
            app_name = path.strip("/")
            # Only remove paths that correspond to known piku app directories
            # to avoid removing manually configured tailscale serve routes
            if exists(join(APP_ROOT, app_name)) or not exists(APP_ROOT):
                _remove_path(path)
                changed = True

    if changed:
        click.echo("-----> Sync complete")
    else:
        click.echo("-----> Everything up to date")


@cli.command("tailscale:setup")
@click.argument("app")
def cmd_setup(app):
    """Register a single app with tailscale serve."""
    live_env = join(ENV_ROOT, app, "LIVE_ENV")
    if not exists(live_env):
        click.echo("-----> Error: No LIVE_ENV found for '{}'".format(app), err=True)
        click.echo("       Has this app been deployed?", err=True)
        sys.exit(1)

    port = None
    with open(live_env) as f:
        for line in f:
            line = line.strip()
            if line.startswith("PORT="):
                port = line.split("=", 1)[1]
                break

    if not port:
        click.echo("-----> Error: No PORT found in LIVE_ENV for '{}'".format(app), err=True)
        click.echo("       This app may not have a web worker.", err=True)
        sys.exit(1)

    if _setup_app(app, port):
        click.echo("-----> Done")
    else:
        sys.exit(1)


@cli.command("tailscale:remove")
@click.argument("app")
def cmd_remove(app):
    """Remove an app from tailscale serve."""
    path = "/{}/".format(app)
    if _remove_path(path):
        click.echo("-----> Done")
    else:
        sys.exit(1)


@cli.command("tailscale:status")
def cmd_status():
    """Show current tailscale serve configuration."""
    rc, stdout, stderr = _run_tailscale(["serve", "status"])
    if rc != 0:
        click.echo("-----> Error: {}".format(stderr), err=True)
        sys.exit(1)

    if not stdout or stdout == "No serve config":
        click.echo("-----> No tailscale serve routes configured")
        return

    click.echo(stdout)

    # Also show which piku web apps exist
    web_apps = _get_web_apps()
    if web_apps:
        click.echo("")
        click.echo("-----> Piku web apps:")
        for app, port in sorted(web_apps.items()):
            click.echo("       {} (port {})".format(app, port))


@cli.command("tailscale:uninstall")
def cmd_uninstall():
    """Remove all tailscale serve routes and disable the sync watcher."""
    click.echo("-----> Resetting tailscale serve config...")
    _run_tailscale(["serve", "reset"])

    click.echo("-----> Disabling systemd watcher...")
    subprocess.run(
        ["systemctl", "--user", "disable", "--now", "piku-tailscale.path"],
        capture_output=True
    )
    # Also try system-level in case installed there
    subprocess.run(
        ["systemctl", "disable", "--now", "piku-tailscale.path"],
        capture_output=True
    )

    click.echo("-----> To complete removal, delete ~/.piku/plugins/piku_tailscale/")
    click.echo("-----> Done")


def cli_commands():
    """Entry point for piku plugin discovery."""
    return cli
