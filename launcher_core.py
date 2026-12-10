"""Core (GUI-free) logic for Chrome Multi Launcher.

Everything in this file is plain Python, so it can be unit-tested on any OS.
The Windows-only parts (reading .lnk files, starting Chrome) live in small
functions that tests replace with fakes.

How launching works
-------------------
* Your Desktop has Chrome shortcuts named ``1.lnk`` .. ``45.lnk`` (group "main")
  and ``-1.lnk`` .. ``-30.lnk`` (group "minus").
* Without a link: the shortcut is simply opened (``os.startfile``).
* With a link: the shortcut is read (target + arguments + start folder), and the
  same Chrome command is started again with the URL added at the end, so each
  Chrome profile opens the link.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

APP_NAME = "ChromeMultiLauncher"

GROUP_MAIN = "main"
GROUP_MINUS = "minus"
GROUPS = (GROUP_MAIN, GROUP_MINUS)

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

DEFAULT_CONFIG: Dict[str, object] = {
    "folder": "",          # empty -> auto-detect Desktop
    "url": "",
    "use_url": True,
    "new_window": False,
    "delay_ms": 600,
    "batch_size": 10,
    "main_count": 45,      # shortcuts 1.lnk .. 45.lnk
    "minus_count": 30,     # shortcuts -1.lnk .. -30.lnk
}


# --------------------------------------------------------------------------
# Targets (which shortcut files exist / are selected)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Target:
    group: str
    number: int

    @property
    def label(self) -> str:
        return f"-{self.number}" if self.group == GROUP_MINUS else str(self.number)

    @property
    def filename(self) -> str:
        return f"{self.label}.lnk"

    def path_in(self, folder) -> Path:
        return Path(folder) / self.filename


def all_targets(main_count: int, minus_count: int) -> List[Target]:
    return [Target(GROUP_MAIN, n) for n in range(1, main_count + 1)] + [
        Target(GROUP_MINUS, n) for n in range(1, minus_count + 1)
    ]


def check_shortcuts(folder, targets: Iterable[Target]) -> Tuple[List[Target], List[Target]]:
    """Return (found, missing) for the given targets inside ``folder``."""
    found: List[Target] = []
    missing: List[Target] = []
    for target in targets:
        (found if target.path_in(folder).is_file() else missing).append(target)
    return found, missing


def default_shortcut_folder() -> str:
    home = Path.home()
    for candidate in (home / "OneDrive" / "Desktop", home / "Desktop"):
        if candidate.is_dir():
            return str(candidate)
    return str(home / "OneDrive" / "Desktop")


def batches(count: int, size: int) -> List[List[int]]:
    """Split 1..count into consecutive groups of ``size`` (the last may be shorter)."""
    return [list(range(a, min(a + size, count + 1))) for a in range(1, count + 1, size)]


# --------------------------------------------------------------------------
# Parsing user input
# --------------------------------------------------------------------------
_RANGE_TOKEN = re.compile(r"^(\d+)\s*(?:-|\.\.|to)\s*(\d+)$", re.IGNORECASE)
_NUMBER_TOKEN = re.compile(r"^\d+$")


def parse_selection(text: str, max_number: int) -> List[int]:
    """Parse text such as ``1-8``, ``1,3,5-9`` or ``all`` into sorted numbers.

    Raises ValueError with a readable message for anything invalid.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Type numbers first, for example 1-8 or 1,3,5-9.")
    if cleaned.lower() == "all":
        return list(range(1, max_number + 1))

    numbers = set()
    for raw in re.split(r"[,;]+", cleaned):
        token = raw.strip()
        if not token:
            continue
        range_match = _RANGE_TOKEN.match(token)
        if range_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            if start > end:
                raise ValueError(f"'{token}': the first number must be smaller.")
        elif _NUMBER_TOKEN.match(token):
            start = end = int(token)
        else:
            raise ValueError(f"'{token}' is not a number or a range like 1-8.")
        if start < 1 or end > max_number:
            raise ValueError(f"'{token}' is outside 1-{max_number}.")
        numbers.update(range(start, end + 1))

    if not numbers:
        raise ValueError("Type numbers first, for example 1-8 or 1,3,5-9.")
    return sorted(numbers)


def parse_range(start_text: str, end_text: str, max_number: int) -> List[int]:
    """Numbers from a From box and a To box, e.g. 5 and 30 -> [5, 6, ..., 30].

    One empty box means just the other number. Reversed boxes are swapped.
    A leading minus sign is ignored, so -5 works for the Minus group.
    Raises ValueError with a readable message for anything invalid.
    """
    values = []
    for raw in (start_text, end_text):
        text = (raw or "").strip().lstrip("-").strip()
        if not text:
            continue
        if not text.isdigit():
            raise ValueError(f"'{raw.strip()}' is not a number.")
        values.append(int(text))
    if not values:
        raise ValueError("Type a From and a To number.")
    start, end = min(values), max(values)
    if start < 1 or end > max_number:
        raise ValueError(f"Numbers must be between 1 and {max_number}.")
    return list(range(start, end + 1))


_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*)://")
_ALLOWED_SCHEMES = {"http", "https", "file", "chrome"}
_IPV4_HOST = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?(/|\?|#|$)")


def normalize_url(raw: Optional[str]) -> Optional[str]:
    """Clean a URL typed by the user.

    Returns None when empty. Adds https:// when missing. Raises ValueError when
    it does not look like a web address.
    """
    text = (raw or "").strip()
    if not text:
        return None
    if re.search(r"\s", text) or any(ord(ch) < 32 for ch in text):
        raise ValueError("The link cannot contain spaces.")

    match = _SCHEME.match(text)
    if match:
        scheme = match.group(1).lower()
        if scheme not in _ALLOWED_SCHEMES:
            raise ValueError(f"'{scheme}://' links are not supported.")
    elif text.lower().startswith(("localhost", "127.0.0.1")) or _IPV4_HOST.match(text):
        text = "http://" + text
    elif "." in text.split("/", 1)[0]:
        text = "https://" + text
    else:
        raise ValueError("That does not look like a web address, e.g. example.com")

    # The URL is placed inside double quotes in the command line.
    return text.replace('"', "%22")


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
def config_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME / "config.json"


def _clamp_int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def load_config(path: Optional[Path] = None) -> Dict[str, object]:
    cfg = dict(DEFAULT_CONFIG)
    try:
        data = json.loads(Path(path or config_path()).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    except (OSError, ValueError):
        pass

    cfg["folder"] = str(cfg["folder"] or "").strip() or default_shortcut_folder()
    cfg["url"] = str(cfg["url"] or "")
    cfg["use_url"] = bool(cfg["use_url"])
    cfg["new_window"] = bool(cfg["new_window"])
    cfg["delay_ms"] = _clamp_int(cfg["delay_ms"], 600, 0, 10000)
    cfg["batch_size"] = _clamp_int(cfg["batch_size"], 10, 1, 200)
    cfg["main_count"] = _clamp_int(cfg["main_count"], 45, 1, 200)
    cfg["minus_count"] = _clamp_int(cfg["minus_count"], 30, 1, 200)
    return cfg


def save_config(cfg: Dict[str, object], path: Optional[Path] = None) -> None:
    target = Path(path or config_path())
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        clean = {k: cfg.get(k, DEFAULT_CONFIG[k]) for k in DEFAULT_CONFIG}
        target.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    except OSError:
        pass  # settings are a convenience; never crash because of them


# --------------------------------------------------------------------------
# Reading .lnk shortcuts (Windows, through PowerShell / WScript.Shell)
# --------------------------------------------------------------------------
@dataclass
class ShortcutInfo:
    path: str
    target: str = ""
    arguments: str = ""
    workdir: str = ""
    error: Optional[str] = None


_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$paths = $env:CML_PATHS -split "`n" | Where-Object { $_ -ne '' }
$shell = New-Object -ComObject WScript.Shell
$result = @()
foreach ($p in $paths) {
    try {
        $lnk = $shell.CreateShortcut($p)
        $result += [pscustomobject]@{
            path = $p
            target = [string]$lnk.TargetPath
            args = [string]$lnk.Arguments
            cwd = [string]$lnk.WorkingDirectory
            error = $null
        }
    } catch {
        $result += [pscustomobject]@{
            path = $p; target = $null; args = $null; cwd = $null
            error = $_.Exception.Message
        }
    }
}
ConvertTo-Json -InputObject $result -Compress -Depth 3
"""


def resolve_shortcuts(paths: Sequence[str], timeout: float = 60.0) -> Dict[str, ShortcutInfo]:
    """Read target / arguments / start folder of many .lnk files in one go."""
    if not IS_WINDOWS:
        raise OSError("Reading .lnk shortcuts only works on Windows.")
    if not paths:
        return {}

    encoded = base64.b64encode(_PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    env = dict(os.environ, CML_PATHS="\n".join(paths))
    proc = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ],
        capture_output=True,
        env=env,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    out = proc.stdout.decode("utf-8-sig", errors="replace").strip()
    if proc.returncode != 0 or not out:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise OSError(err or f"PowerShell exited with code {proc.returncode}")

    rows = json.loads(out)
    if isinstance(rows, dict):
        rows = [rows]
    infos: Dict[str, ShortcutInfo] = {}
    for row in rows:
        path = row.get("path") or ""
        infos[path] = ShortcutInfo(
            path=path,
            target=(row.get("target") or "").strip(),
            arguments=(row.get("args") or "").strip(),
            workdir=(row.get("cwd") or "").strip(),
            error=row.get("error"),
        )
    return infos


def build_command(info: ShortcutInfo, url: Optional[str] = None, new_window: bool = False) -> str:
    """Build the Chrome command line: "<target>" <shortcut args> [--new-window] "<url>"."""
    parts = [f'"{info.target}"']
    if info.arguments:
        parts.append(info.arguments)
    if new_window:
        parts.append("--new-window")
    if url:
        parts.append(f'"{url}"')
    return " ".join(parts)


# --------------------------------------------------------------------------
# Starting processes (Windows)
# --------------------------------------------------------------------------
def start_shortcut(path: str) -> None:
    """Open a .lnk exactly like double-clicking it."""
    if not IS_WINDOWS:
        raise OSError("Opening .lnk shortcuts only works on Windows.")
    os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606


def open_command(command: str, cwd: Optional[str] = None) -> None:
    """Start a command detached, so Chrome keeps running if this app closes."""
    if IS_WINDOWS:
        subprocess.Popen(
            command,
            cwd=cwd,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        )
    else:
        subprocess.Popen(
            shlex.split(command),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


# --------------------------------------------------------------------------
# Launching many shortcuts
# --------------------------------------------------------------------------
@dataclass
class LaunchResult:
    target: Target
    ok: bool
    message: str


def launch_targets(
    targets: Iterable[Target],
    folder,
    url: Optional[str] = None,
    new_window: bool = False,
    delay_ms: int = 600,
    *,
    resolver: Callable[[Sequence[str]], Dict[str, ShortcutInfo]] = resolve_shortcuts,
    opener: Callable[[str, Optional[str]], None] = open_command,
    starter: Callable[[str], None] = start_shortcut,
    on_progress: Optional[Callable[[int, int, LaunchResult], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> List[LaunchResult]:
    """Open every target shortcut in order.

    ``url`` empty and ``new_window`` False -> shortcuts are just opened.
    Otherwise each shortcut is read and Chrome is started with the URL added.
    """
    targets = list(targets)
    total = len(targets)
    need_resolve = bool(url) or new_window

    paths = {t: str(t.path_in(folder)) for t in targets}
    present = [paths[t] for t in targets if Path(paths[t]).is_file()]

    infos: Dict[str, ShortcutInfo] = {}
    resolve_error: Optional[str] = None
    if need_resolve and present:
        try:
            infos = resolver(present)
        except Exception as exc:  # PowerShell missing, timeout, bad output ...
            resolve_error = str(exc) or exc.__class__.__name__

    results: List[LaunchResult] = []
    for index, target in enumerate(targets, start=1):
        if should_stop is not None and should_stop():
            break

        path = paths[target]
        result = _launch_one(
            target, path, url, new_window, need_resolve, infos, resolve_error, opener, starter
        )
        results.append(result)
        if on_progress is not None:
            on_progress(index, total, result)

        if index < total and delay_ms > 0:
            sleep(delay_ms / 1000.0)
    return results


def _launch_one(
    target: Target,
    path: str,
    url: Optional[str],
    new_window: bool,
    need_resolve: bool,
    infos: Dict[str, ShortcutInfo],
    resolve_error: Optional[str],
    opener: Callable[[str, Optional[str]], None],
    starter: Callable[[str], None],
) -> LaunchResult:
    if not Path(path).is_file():
        return LaunchResult(target, False, "shortcut file not found")
    try:
        if not need_resolve:
            starter(path)
            return LaunchResult(target, True, "opened")

        if resolve_error:
            return LaunchResult(target, False, f"could not read shortcut: {resolve_error}")
        info = infos.get(path)
        if info is None:
            return LaunchResult(target, False, "could not read shortcut")
        if info.error:
            return LaunchResult(target, False, f"could not read shortcut: {info.error}")
        if not info.target:
            return LaunchResult(target, False, "shortcut has no target program")

        workdir = info.workdir if info.workdir and Path(info.workdir).is_dir() else None
        opener(build_command(info, url, new_window), workdir)
        return LaunchResult(target, True, f"opened with link" if url else "opened")
    except Exception as exc:
        return LaunchResult(target, False, str(exc) or exc.__class__.__name__)
