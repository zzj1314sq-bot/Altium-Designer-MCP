"""Cross-process IPC serialization, process identity and durable no-replay journal."""
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
import ctypes
from ctypes import wintypes as wt
import hashlib,json,os,time,uuid

MANAGED_REVISION='ad26-community-v1.4.0'
READ_COMMANDS=frozenset(('application.ping','application.get_version','application.get_open_documents','application.get_active_document','project.get_focused','project.get_open_projects','project.get_project_path','project.get_documents','project.get_messages','project.get_compile_freshness','project.get_design_stats','project.get_nets','project.find_component','project.get_bom','generic.query_objects','generic.get_sch_geometry','library.get_component_details','library.get_components','library.get_footprints','library.get_footprint_pads','pcb.get_board_statistics','pcb.get_components','pcb.get_layer_stackup','pcb.get_mech_layer_names'))

def stamp():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
def read(path,default=None):
    path=Path(path)
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else default
def atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with tmp.open('w',encoding='utf-8',newline='\n') as stream:
        json.dump(value,stream,ensure_ascii=True,indent=2);stream.flush();os.fsync(stream.fileno())
    os.replace(tmp,path)
def mutating(command,params):
    if command in READ_COMMANDS:return False
    if command=='application.document_action' and params.get('action')=='inspect':return False
    return True

@contextmanager
def mutex(profile,kind='ipc',timeout=3):
    """Kernel mutex is released on owner death; durable journal survives it."""
    key=hashlib.sha256(str(Path(profile['workspace']).resolve()).encode()).hexdigest()[:24]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wt.BOOL,wt.LPCWSTR];kernel.CreateMutexW.restype=wt.HANDLE
    kernel.WaitForSingleObject.argtypes=[wt.HANDLE,wt.DWORD];kernel.WaitForSingleObject.restype=wt.DWORD
    kernel.ReleaseMutex.argtypes=[wt.HANDLE];kernel.CloseHandle.argtypes=[wt.HANDLE]
    handle=kernel.CreateMutexW(None,False,'Local\\AD26Managed_'+key+'_'+kind)
    if not handle:raise ctypes.WinError(ctypes.get_last_error())
    acquired=False
    try:
        result=kernel.WaitForSingleObject(handle,round(timeout*1000))
        if result not in (0,0x80):raise RuntimeError('BUSY: another AD26 '+kind+' operation owns this session')
        acquired=True;yield
    finally:
        if acquired:kernel.ReleaseMutex(handle)
        kernel.CloseHandle(handle)

def process_identity(pid):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wt.DWORD,wt.BOOL,wt.DWORD];kernel.OpenProcess.restype=wt.HANDLE
    kernel.GetProcessTimes.argtypes=[wt.HANDLE,*([ctypes.POINTER(wt.FILETIME)]*4)]
    kernel.QueryFullProcessImageNameW.argtypes=[wt.HANDLE,wt.DWORD,wt.LPWSTR,ctypes.POINTER(wt.DWORD)]
    kernel.CloseHandle.argtypes=[wt.HANDLE]
    handle=kernel.OpenProcess(0x1000,False,int(pid))
    if not handle:raise RuntimeError('HOST_EXITED: selected AD process is unavailable')
    try:
        created,exited,kern,user=(wt.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle,ctypes.byref(created),ctypes.byref(exited),ctypes.byref(kern),ctypes.byref(user)):raise ctypes.WinError(ctypes.get_last_error())
        size=wt.DWORD(32768);name=ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle,0,name,ctypes.byref(size)):raise ctypes.WinError(ctypes.get_last_error())
        return {'pid':int(pid),'created':str((created.dwHighDateTime<<32)|created.dwLowDateTime),'exe':name.value}
    finally:kernel.CloseHandle(handle)

def binding_path(p):return Path(p['workspace'])/'host-binding.json'
def binding(p):return read(binding_path(p))
def check_binding(p):
    if p.get('revision')!=MANAGED_REVISION:return None
    value=binding(p)
    if not value:raise RuntimeError('NOT_CONNECTED: call the managed lifecycle entry first')
    actual=process_identity(value['host']['pid'])
    if actual!=value['host']:raise RuntimeError('HOST_CHANGED: PID or creation time changed; stale connection rejected')
    if Path(actual['exe']).resolve()!=Path(p['exe']).resolve():raise RuntimeError('WRONG_HOST')
    return value

def journal_path(p,rid):return Path(p['workspace'])/'transactions'/(rid+'.json')
def pending_index(p,rid):return Path(p['workspace'])/'transactions'/'pending'/(rid+'.json')
def unresolved(p):
    """Resolve only real matching late replies; never infer that a write failed."""
    pending=[]
    indexes=list((Path(p['workspace'])/'transactions'/'pending').glob('*.json'))
    marker=Path(p['workspace'])/'transactions'/'pending-index-version.json'
    if not marker.exists():
        for path in (Path(p['workspace'])/'transactions').glob('*.json'):
            item=read(path)
            if item.get('phase') in ('prepared','dispatching','dispatched','unknown'):atomic(pending_index(p,item['id']),{'id':item['id']})
        atomic(marker,{'version':1});indexes=list((Path(p['workspace'])/'transactions'/'pending').glob('*.json'))
    for index in indexes:
        path=journal_path(p,read(index)['id'])
        item=read(path)
        if not item or item.get('phase') not in ('prepared','dispatching','dispatched','unknown'):
            index.unlink(missing_ok=True);continue
        response=read(Path(p['workspace'])/('response_'+item['id']+'.json'))
        expected=item.get('identity',{})
        if response and all(response.get(k)==v for k,v in expected.items()):
            item.update(phase='completed' if response.get('success') else 'rejected',resolved_at=stamp(),response=response);atomic(path,item);index.unlink(missing_ok=True)
        elif item.get('mutating') and item.get('phase')!='prepared':pending.append(item)
    # Old clients also used this workspace; do not let startup purge unknown writes.
    for path in Path(p['workspace']).glob('request_*.json'):
        item=read(path);rid=item.get('id','')
        if not journal_path(p,rid).exists() and mutating(item.get('command',''),item.get('params',{})):
            pending.append({'id':rid,'command':item.get('command'),'phase':'legacy_pending','mutating':True})
    return pending

def admission(p,command,params):
    desired=control(p)
    if desired.get('desired') in ('shutdown','native','detaching') and desired.get('owner_pid')!=os.getpid():
        raise RuntimeError('ENGINE_RESERVED: '+desired['desired']+'; no concurrent IPC or restart')
    if command not in READ_COMMANDS and command != 'application.stop_server':
        raise ValueError('Unlisted command')

def prepare(p,rid,command,params,epoch=None):
    item={'id':rid,'command':command,'params':params,'mutating':mutating(command,params),'phase':'prepared','created_at':stamp(),'owner_pid':os.getpid(),'identity':{'id':rid,'instance_id':'ad26','session_id':p['session_id'],'protocol_version':26,'revision':p['revision']}}
    if epoch:item['identity']['runtime_epoch']=epoch
    atomic(journal_path(p,rid),item);atomic(pending_index(p,rid),{'id':rid});return item
def update(p,item,phase,**details):
    item.update(phase=phase,updated_at=stamp(),**details);atomic(journal_path(p,item['id']),item)
    if phase in ('completed','rejected','not_sent'):pending_index(p,item['id']).unlink(missing_ok=True)

def control(p):return read(Path(p['workspace'])/'lifecycle-control.json',{})
def set_control(p,desired,**details):atomic(Path(p['workspace'])/'lifecycle-control.json',dict(desired=desired,at=stamp(),**details))
