"""Enumerate Altium instances and observe launcher exit. Never force kill."""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

EXE_NAME = 'X2.EXE'

# A process younger than this is still considered "booting", never an orphan.
BOOT_GRACE_S = 45.0
# A launcher we spawned must exit (hand-off) or show a window within this.
LAUNCHER_GRACE_S = 12.0

user32 = ctypes.WinDLL('user32', use_last_error=True)
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _visible_titled_windows(pids: set[int]) -> dict[int, list[str]]:
    """Map pid -> list of visible window titles. Hidden windows do not count."""
    found: dict[int, list[str]] = {}

    def callback(hwnd, _lparam):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0 and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if title:
                    found.setdefault(pid.value, []).append(title)
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return found


def _list_x2_processes() -> list[dict]:
    """Enumerate X2 processes via tasklist.

    Deliberately does NOT read process StartTime: on Windows that requires access
    rights an AD launched with elevation does not grant, and the resulting
    exception silently emptied the whole enumeration. Orphan detection therefore
    uses a two-sample settle window instead of process age (see classify()).
    """
    # Get-Process with only Id/WorkingSet64. NEVER add StartTime here: reading it
    # on an elevated X2 throws "Access denied", and with ErrorActionPreference
    # silently set, that exception empties the whole enumeration and the guard
    # reports nothing while the zombie sits there. Orphan detection must not
    # depend on privileges we do not have.
    script = ("Get-Process -Name 'X2' -ErrorAction SilentlyContinue | "
              "ForEach-Object { $_.Id.ToString() + '|' + $_.WorkingSet64.ToString() }")
    rows = []
    try:
        raw = subprocess.check_output(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
            stderr=subprocess.DEVNULL, text=True, timeout=25)
    except Exception as error:                              # noqa: BLE001
        return [{'error': repr(error)}]

    for line in raw.splitlines():
        parts = [p.strip() for p in line.split('|')]
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        rows.append({'pid': int(parts[0]),
                     'working_set': int(parts[1]) if parts[1].isdigit() else 0})
    return rows


def classify(host_pid: int | None = None,
             owned_pids: set[int] | None = None) -> dict:
    """Return an observation report. Never mutates anything."""
    owned = set(owned_pids or ())
    procs = _list_x2_processes()
    pids = {p['pid'] for p in procs if 'pid' in p}
    windows = _visible_titled_windows(pids) if pids else {}
    now = time.time()

    instances = []
    for proc in procs:
        if 'pid' not in proc:
            instances.append({'pid': None, 'state': 'enumeration-failed',
                              'detail': proc.get('error')})
            continue
        pid = proc['pid']
        titles = windows.get(pid, [])
        if titles:
            state = 'running-visible'
        elif pid == host_pid:
            state = 'host-without-window'      # MCP host whose form is hidden
        elif pid in owned:
            state = 'orphan-owned'
        else:
            state = 'windowless'               # unconfirmed until settle re-samples
        instances.append({
            'pid': pid,
            'state': state,
            'window_titles': titles,
            'windowless_since': None,
            'working_set_mb': round(proc['working_set'] / (1024 * 1024)),
            'is_mcp_host': pid == host_pid,
            'is_owned_launcher': pid in owned,
        })

    counts: dict[str, int] = {}
    for item in instances:
        counts[item['state']] = counts.get(item['state'], 0) + 1

    return {
        'observed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'exe': EXE_NAME,
        'total': len(instances),
        'state_counts': counts,
        'instances': instances,
        'notes': [
            'Multiple instances are allowed.',
            'Only orphan-* states indicate a process with no visible window past the grace period.',
            'orphan-owned may be reaped automatically; orphan-unowned is reported only.',
        ],
    }


def reap_launcher(pid: int, grace_s: float = LAUNCHER_GRACE_S) -> dict:
    """Supervise a process we spawned. Terminate it if it neither exits nor shows a window."""
    deadline = time.time() + grace_s
    while time.time() < deadline:
        procs = {p.get('pid'): p for p in _list_x2_processes() if 'pid' in p}
        if pid not in procs:
            return {'pid': pid, 'outcome': 'exited', 'detail': 'hand-off completed or process gave up'}
        if _visible_titled_windows({pid}).get(pid):
            return {'pid': pid, 'outcome': 'windowed', 'detail': 'became a visible instance'}
        time.sleep(0.25)

    titles = _visible_titled_windows({pid}).get(pid)
    if titles:
        return {'pid': pid, 'outcome': 'windowed-late', 'detail': titles}
    # No-window is not proof that the process has no design data. The caller
    # records this owned launcher and stops; it may request a normal exit only.
    return {'pid':pid,'outcome':'unresolved-windowless','detail':
            f'No hand-off after {grace_s}s. Preserved; window absence never authorizes termination.'}


WINDOWLESS_STATES = ('windowless', 'orphan-owned', 'orphan-unowned')


def sweep(kill_orphans: bool = False, host_pid: int | None = None,
          settle: float = 0.0, owned_pids: set[int] | None = None) -> dict:
    """Classify every instance; confirm orphans across a settle window.

    A single sample cannot tell "booting" from "stuck": a process that just
    started has no window yet either. With settle > 0 the windowless set is
    sampled twice and only PIDs windowless in BOTH samples become orphans.
    Killing requires settle > 0 — a caller may not reap on a single glance.
    """
    owned = set(owned_pids or ())
    first = classify(host_pid=host_pid, owned_pids=owned)
    windowless_first = {i['pid'] for i in first['instances']
                        if i['state'] in WINDOWLESS_STATES}

    report = first
    if settle > 0 and windowless_first:
        time.sleep(settle)
        second = classify(host_pid=host_pid, owned_pids=owned)
        still = {i['pid'] for i in second['instances']
                 if i['state'] in WINDOWLESS_STATES}
        confirmed = windowless_first & still
        for item in second['instances']:
            if item['pid'] in confirmed and item['state'] == 'windowless':
                item['state'] = ('orphan-owned' if item['pid'] in owned
                                 else 'orphan-unowned')
                item['windowless_since'] = round(settle, 1)
        report = second

    killed = []
    if kill_orphans:
        if settle <= 0:
            report['refused'] = 'kill requires --settle > 0 (single sample cannot prove an orphan)'
        else:
            report['refused']='Automatic termination disabled: ownership and absence of windows do not prove document safety. Use managed normal shutdown.'

    counts: dict[str, int] = {}
    for item in report['instances']:
        counts[item['state']] = counts.get(item['state'], 0) + 1
    report['state_counts'] = counts
    report['killed'] = killed
    report['kill_requested'] = kill_orphans
    report['settle_seconds'] = settle
    return report


def _arg(name: str, default=None):
    argv = sys.argv
    if name in argv:
        index = argv.index(name)
        if index + 1 < len(argv):
            return argv[index + 1]
    return default


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else 'list'
    host = _arg('--host')
    host_pid = int(host) if host and host.isdigit() else None

    if command == 'windows':
        pid = _arg('--pid')
        if not pid or not pid.isdigit():
            print('usage: instance_guard.py windows --pid <pid>')
            return 2
        print(json.dumps({'pid': int(pid),
                          'visible_titled_windows': _visible_titled_windows({int(pid)}).get(int(pid), [])},
                         ensure_ascii=False, indent=2))
        return 0

    if command == 'reap':
        pid = _arg('--pid')
        if not pid or not pid.isdigit():
            print('usage: instance_guard.py reap --pid <pid>')
            return 2
        grace = _arg('--grace')
        result = reap_launcher(int(pid), float(grace) if grace else LAUNCHER_GRACE_S)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['outcome'] in ('exited', 'windowed', 'windowed-late', 'reaped') else 1

    if command in ('list', 'sweep'):
        settle_arg = _arg('--settle')
        settle = float(settle_arg) if settle_arg else 0.0
        report = sweep(kill_orphans='--kill-orphans' in sys.argv,
                       host_pid=host_pid, settle=settle)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(__doc__)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
