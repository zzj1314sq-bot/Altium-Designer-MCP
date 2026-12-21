"""Observe AD26 and dispatch supervised X2 URI launchers; never save designs."""
import argparse
import json
from pathlib import Path
import subprocess
import time
import os
import sys

import client
import runtime_config
import instance_guard
import managed_io


def observe(profile, action, **details):
    report = instance_guard.sweep(settle=0)
    report.update(action=action, **details)
    (Path(profile['workspace']) / 'instances.json').write_text(
        json.dumps(report, ensure_ascii=True, indent=2), encoding='utf-8')
    return report


def last_marker(text):
    markers = [line for line in text.splitlines()
               if ',_session_start,' in line or ',_session_end,' in line]
    return markers[-1] if markers else None


def inspect(profile):
    command = ("Get-CimInstance Win32_Process -Filter \"Name='X2.EXE'\" | "
               "Select-Object ProcessId,ExecutablePath,CreationDate | ConvertTo-Json -Compress")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-Command', command],
                            capture_output=True, text=True, check=True, timeout=8)
    processes = json.loads(result.stdout) if result.stdout.strip() else []
    if isinstance(processes, dict):
        processes = [processes]
    # Enumeration is independent of MainWindowHandle; hidden windows do not
    # establish that a process is abandoned.
    import ctypes
    from ctypes import wintypes as wt
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    windows = []
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user.IsWindowVisible.argtypes = [wt.HWND]
    user.IsWindowEnabled.argtypes = [wt.HWND]
    user.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user.EnumWindows.argtypes = [callback, wt.LPARAM]
    pids = {p['ProcessId'] for p in processes}

    @callback
    def visit(handle, unused):
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value in pids and user.IsWindowVisible(handle):
            title = ctypes.create_unicode_buffer(2048)
            cls = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(handle, title, len(title))
            user.GetClassNameW(handle,cls,len(cls))
            windows.append(dict(pid=pid.value, handle=int(handle), title=title.value,
                                cls=cls.value,enabled=bool(user.IsWindowEnabled(handle))))
        return True

    user.EnumWindows(visit, 0)
    log = Path(profile['workspace']) / 'activity.log'
    marker = last_marker(log.read_text(encoding='utf-8-sig', errors='replace')) if log.exists() else None
    return dict(processes=processes, windows=windows, last_marker=marker)


def require_host(profile, state):
    if not state['processes']:raise RuntimeError('AD_NOT_RUNNING: no AD process exists')
    candidates = [p['ProcessId'] for p in state['processes']
                  if (p.get('ExecutablePath') or '').casefold() == profile['exe'].casefold()
                  and any(w['pid'] == p['ProcessId'] and 'Altium' in w['title']
                          for w in state['windows'])]
    selected = profile.get('host_pid')
    if selected in candidates:
        return selected
    if len(candidates) == 1:
        return candidates[0]
    raise RuntimeError('Target AD26 is ambiguous; select host_pid. Other instances are allowed.')


def ensure_connected(profile):
    if profile.get('revision')==managed_io.MANAGED_REVISION:
        return ensure_managed(profile)
    raise ValueError('Wrong release')

def blockers(state,pid):
    rows=[w for w in state['windows'] if w['pid']==pid]
    return [w for w in rows if w.get('cls') in ('TShowException','TMessageForm','TThemedTaskDialog','TForm_RunScriptParameters','#32770') or w.get('title')=='查找相似对象' or (w.get('cls')=='TDocumentForm' and w.get('enabled') is False)]

def stop_managed(profile,exchange=client.exchange):
    log=Path(profile['workspace'])/'activity.log'
    marker=last_marker(log.read_text(encoding='utf-8-sig')) if log.exists() else ''
    if marker and ',_session_end,' in marker:return {'already_stopped':True}
    offset=log.stat().st_size if log.exists() else 0
    response=exchange(profile,'application.stop_server')
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        if log.exists() and b',_session_end,' in log.read_bytes()[offset:]:return response
        time.sleep(.05)
    raise RuntimeError('STOP_UNCONFIRMED: no new session_end; no normal exit sent')

def ensure_managed(profile):
    """One startup per real host identity; modal/unknown writes never cause relaunch."""
    with managed_io.mutex(profile,'lifecycle',timeout=1):
        state=inspect(profile)
        if not state['processes']:raise RuntimeError('AD_NOT_RUNNING: no process spawned by a health check')
        pid=require_host(profile,state)
        candidates=[x for x in state['processes'] if (x.get('ExecutablePath') or '').casefold()==profile['exe'].casefold()]
        if len(candidates)!=1:raise RuntimeError('MULTIPLE_HOSTS: automatic URI forwarding is ambiguous; no launch')
        blocked=blockers(state,pid)
        if blocked:raise RuntimeError('UI_BLOCKED: '+json.dumps(blocked,ensure_ascii=False))
        host=managed_io.process_identity(pid);workspace=Path(profile['workspace'])
        desired=managed_io.control(profile)
        if desired.get('desired') in ('shutdown','native'):
            raise RuntimeError('SESSION_DETACHED: '+desired['desired']+' owns the engine; no automatic restart')
        pending=managed_io.unresolved(profile)
        if pending:raise RuntimeError('UNKNOWN_WRITE_PENDING: '+','.join(x['id'] for x in pending))
        bound=managed_io.binding(profile)
        log=workspace/'activity.log'
        marker=state['last_marker'] or ''
        if bound and bound['host']==host and bound.get('phase')=='active' and ',_session_start,' in marker:
            try:return runtime_config.check_handshake(client.direct_handshake(profile),runtime_config.load()[1])
            except (TimeoutError,ValueError) as exc:
                raise RuntimeError('SERVICE_UNRESPONSIVE: inspect current host; startup was not repeated') from exc
        attempt_path=workspace/'lifecycle-attempt.json';attempt=managed_io.read(attempt_path)
        if attempt and attempt['host']==host and attempt.get('phase') in ('dispatched','unknown'):
            fresh=log.read_bytes()[attempt['log_offset']:] if log.exists() else b''
            if b',_session_start,' in fresh and b',_scheduler_first_tick,' in fresh and attempt['epoch'].encode() in fresh:
                bound=dict(host=host,epoch=attempt['epoch'],phase='active',at=managed_io.stamp());managed_io.atomic(managed_io.binding_path(profile),bound)
                hand=runtime_config.check_handshake(client.direct_handshake(profile),runtime_config.load()[1])
                attempt['phase']='verified';managed_io.atomic(attempt_path,attempt);return hand
            raise RuntimeError('START_OUTCOME_UNKNOWN: same host startup is latched; no second launcher')
        # Preserve superseded evidence; PID reuse is detected by creation time.
        if attempt:
            managed_io.atomic(workspace/'lifecycle-history'/('attempt-'+attempt['epoch']+'.json'),attempt)
        import uuid
        epoch=uuid.uuid4().hex;offset=log.stat().st_size if log.exists() else 0
        (workspace/'runtime-epoch.txt').write_text(epoch,encoding='ascii')
        managed_io.atomic(managed_io.binding_path(profile),dict(host=host,epoch=epoch,phase='starting',at=managed_io.stamp()))
        attempt=dict(host=host,epoch=epoch,log_offset=offset,phase='prepared',at=managed_io.stamp())
        managed_io.atomic(attempt_path,attempt)
        project=str(Path(profile['scripts'])/'Altium_API.PrjScr')
        uri='DXPProcess://ScriptingSystem:RunScript?ProjectName='+project+'|ProcName=Dispatcher.pas>StartMCPServer'
        si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
        launcher=subprocess.Popen([profile['exe'],uri],startupinfo=si)
        attempt.update(phase='dispatched',launcher_pid=launcher.pid);managed_io.atomic(attempt_path,attempt)
        try:
            attempt['launcher_result']=instance_guard.reap_launcher(launcher.pid)
            managed_io.atomic(attempt_path,attempt)
            if attempt['launcher_result']['outcome']!='exited':raise RuntimeError('LAUNCHER_NOT_EXITED: no subsequent dispatch')
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                fresh=log.read_bytes()[offset:] if log.exists() else b''
                if b',_session_start,' in fresh and b',_scheduler_first_tick,' in fresh and epoch.encode() in fresh:break
                current=inspect(profile)
                if blockers(current,pid):raise RuntimeError('UI_BLOCKED_DURING_START: startup remains latched')
                time.sleep(.2)
            else:raise TimeoutError('No fresh epoch and first tick; no startup retry')
            if managed_io.process_identity(pid)!=host:raise RuntimeError('HOST_CHANGED_DURING_START')
            managed_io.atomic(managed_io.binding_path(profile),dict(host=host,epoch=epoch,phase='active',at=managed_io.stamp()))
            hand=runtime_config.check_handshake(client.direct_handshake(profile),runtime_config.load()[1])
            attempt.update(phase='verified',handshake=hand,fresh_log=fresh.decode('utf-8-sig'));managed_io.atomic(attempt_path,attempt)
            return hand
        except Exception as exc:
            attempt.update(phase='unknown',error=str(exc));managed_io.atomic(attempt_path,attempt);raise
