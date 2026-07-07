"""macOS desktop notifications via osascript (zero external deps)."""

from __future__ import annotations

import shutil
import subprocess


def _escape(text: str) -> str:
    # AppleScript string escaping: backslash and double-quote.
    return text.replace("\\", "\\\\").replace('"', '\\"')


def desktop(message: str, title: str = "Quant Intern Scraper") -> bool:
    """Show a macOS notification. Returns False if osascript is unavailable."""
    if shutil.which("osascript") is None:
        return False
    script = f'display notification "{_escape(message)}" with title "{_escape(title)}"'
    return _run_osascript(script)


def text(number: str, message: str) -> bool:
    """Send an iMessage/SMS to a phone number via the macOS Messages app.

    Requires Messages to be signed in; the first send triggers a one-time
    macOS automation-permission prompt. Returns False on failure (e.g. the
    number isn't reachable) without raising, so the cycle keeps going.
    """
    if not number or shutil.which("osascript") is None:
        return False
    num = _escape(number)
    msg = _escape(message)
    script = (
        'tell application "Messages"\n'
        '    set targetService to 1st account whose service type = iMessage\n'
        f'    set targetBuddy to participant "{num}" of targetService\n'
        f'    send "{msg}" to targetBuddy\n'
        'end tell'
    )
    return _run_osascript(script)


def _run_osascript(script: str) -> bool:
    try:
        subprocess.run(
            ["osascript", "-e", script],
            check=True,
            capture_output=True,
            timeout=15,
        )
        return True
    except (subprocess.SubprocessError, OSError):
        return False
