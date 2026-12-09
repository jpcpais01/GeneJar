"""Start GeneJar on this computer and open it in the browser.

    genejar                      start (or just open, if it's already running) and open the browser
    genejar --no-browser         start without opening the browser (used when starting at login)
    genejar --autostart on|off   start GeneJar automatically every time you log in, or stop doing that

Everything runs locally: the browser is only the screen.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_ID = "com.genejar.app"


def _url(port: int) -> str:
    return f"http://localhost:{port}"


def _running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
            return b'"ok"' in r.read()
    except Exception:  # noqa: BLE001
        return False


def _open_when_ready(port: int) -> None:
    for _ in range(120):
        if _running(port):
            webbrowser.open(_url(port))
            return
        time.sleep(0.5)


def _start_command() -> list[str]:
    """How to start GeneJar silently at login, using the same Python that runs now."""
    py = Path(sys.executable)
    if platform.system() == "Windows":
        pyw = py.with_name("pythonw.exe")
        py = pyw if pyw.exists() else py
    return [str(py), "-m", "genejar.launcher", "--no-browser"]


def autostart_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist"
    if system == "Windows":
        return (Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
                / "GeneJar.vbs")
    return Path.home() / ".config" / "autostart" / "genejar.desktop"


def autostart(on: bool) -> str:
    system = platform.system()
    cmd = _start_command()
    if system == "Darwin":
        path = Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist"
        if not on:
            subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
            path.unlink(missing_ok=True)
            return "GeneJar will no longer start at login."
        args = "".join(f"<string>{a}</string>" for a in cmd)
        path.parent.mkdir(parents=True, exist_ok=True)
        log = Path.home() / ".genejar" / "genejar.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>{APP_ID}</string>
<key>ProgramArguments</key><array>{args}</array>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><false/>
<key>StandardOutPath</key><string>{log}</string>
<key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
""")
        subprocess.run(["launchctl", "load", str(path)], capture_output=True)
        return f"GeneJar will start by itself when you log in. Just open {_url(8000)}."
    if system == "Windows":
        startup = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        path = startup / "GeneJar.vbs"
        if not on:
            path.unlink(missing_ok=True)
            return "GeneJar will no longer start at login."
        quoted = " ".join(f'""{a}""' for a in cmd)
        path.write_text(f'CreateObject("WScript.Shell").Run "{quoted}", 0, False\n')
        return f"GeneJar will start by itself when you log in. Just open {_url(8000)}."
    # Linux and other XDG desktops
    path = Path.home() / ".config" / "autostart" / "genejar.desktop"
    if not on:
        path.unlink(missing_ok=True)
        return "GeneJar will no longer start at login."
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\nType=Application\nName=GeneJar\n"
                    f"Exec={' '.join(cmd)}\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n")
    return f"GeneJar will start by itself when you log in. Just open {_url(8000)}."


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="genejar", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=int(os.environ.get("GENEJAR_PORT", 8000)))
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--autostart", choices=["on", "off"])
    a = ap.parse_args(argv)

    if a.autostart:
        print(autostart(a.autostart == "on"))
        return
    if _running(a.port):
        if not a.no_browser:
            webbrowser.open(_url(a.port))
        print(f"GeneJar is already running at {_url(a.port)}")
        return

    import uvicorn  # imported late so --autostart works instantly

    if not a.no_browser:
        threading.Thread(target=_open_when_ready, args=(a.port,), daemon=True).start()
    width = min(shutil.get_terminal_size((80, 20)).columns, 72)
    print("=" * width)
    print(f"  GeneJar is running at {_url(a.port)}")
    print("  Keep this window open while you use it. Close it to stop GeneJar.")
    print("=" * width, flush=True)
    # Only reachable from this computer.
    uvicorn.run("genejar.app:app", host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
