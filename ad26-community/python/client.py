"""AD26 bootstrap IPC client and standalone MCP stdio server (standard library)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid
import re
import shutil
import managed_io

ROOT = Path(__file__).resolve().parent
from mcp_contract import admit_request

def load_profile(path):
    if not path:
        raise ValueError('An explicit AD26 profile is required; automatic selection is disabled')
    path = Path(path)
    p = json.loads(path.read_text(encoding='utf-8'))
    if not re.fullmatch('[0-9a-f]{32}', p.get('session_id', '')):
        raise ValueError('Invalid session identifier')
    base = (ROOT / 'candidates' / p['session_id']).resolve()
    if path.resolve() != base / 'profile.json' or p['instance_id'] != 'ad26' or p['protocol_version'] != 26:
        raise ValueError('Invalid candidate identity')
    if p['revision'] != managed_io.MANAGED_REVISION:
        raise ValueError('Different release')
    pinned = json.loads((ROOT / 'runtime-release.json').read_text(encoding='utf-8'))
    if p['exe'] != pinned['exe'] or not Path(p['exe']).is_file():
        raise ValueError('Wrong AD executable')
    if p['capabilities'] != ['application.ping', 'application.get_version', 'application.stop_server', 'application.get_open_documents', 'application.get_active_document', 'project.get_focused', 'project.get_open_projects', 'project.get_project_path', 'project.get_documents', 'project.get_messages', 'project.get_compile_freshness', 'project.get_design_stats', 'project.get_nets', 'project.find_component', 'project.get_bom', 'generic.query_objects', 'library.get_component_details', 'library.get_components', 'library.get_footprints', 'library.get_footprint_pads', 'pcb.get_board_statistics', 'pcb.get_components', 'pcb.get_layer_stackup', 'pcb.get_mech_layer_names', 'generic.get_sch_geometry']:
        raise ValueError('Wrong command inventory')
    if set(p['files']) != set(['Altium_API.PrjScr', 'Application.pas', 'Dispatcher.pas', 'Main.pas', 'PCB.pas', 'Project.pas', 'StatusForm.dfm', 'StatusForm.pas', 'Utils.pas', 'Generic.pas', 'Library.pas']):
        raise ValueError('Unexpected native source inventory')
    workspace = Path(p['workspace']).resolve()
    allowed = ROOT / 'ipc' / p['session_id']
    if workspace != allowed.resolve():
        raise ValueError('Workspace outside isolated session')
    if Path(p['scripts']).resolve() != base / 'scripts':
        raise ValueError('Unexpected scripts path')
    for name, hashes in p['files'].items():
        if Path(name).name != name or hashlib.sha256((base / 'scripts' / name).read_bytes()).hexdigest() != hashes['candidate_sha256']:
            raise ValueError('Candidate source integrity mismatch')
    return p

def validate_response(p, request_id, response):
    for key, expected in [('id', request_id), ('instance_id', 'ad26'),
                          ('session_id', p['session_id']), ('protocol_version', 26),
                          ('revision', p['revision'])]:
        if response.get(key) != expected:
            raise ValueError(f'Response identity mismatch: {key}')
    return response

def exchange(p, command, timeout=12, params=None):
    params=params or {}
    admit_request(26, command, params or {})
    if command not in p['capabilities']:
        raise ValueError('Capability disabled')
    if p.get('revision')==managed_io.MANAGED_REVISION and not p.get('_lifecycle_probe'):
        log=Path(p['workspace'])/'activity.log'
        if log.exists():
            import lifecycle
            marker=lifecycle.last_marker(log.read_text(encoding='utf-8-sig')) or ''
            if ',_session_end,' in marker and command!='application.stop_server':lifecycle.ensure_managed(p)
    with managed_io.mutex(p):
        managed_io.admission(p,command,params)
        bound=managed_io.check_binding(p)
        return _exchange_locked(p,command,timeout,params,bound)

def _exchange_locked(p,command,timeout,params,bound):
    workspace = Path(p['workspace'])
    request_id = uuid.uuid4().hex
    request = dict(protocol_version=26, instance_id='ad26', session_id=p['session_id'],
                   id=request_id, command=command, params=params or {})
    epoch=bound['epoch'] if bound else None
    if epoch:request['runtime_epoch']=epoch
    item=managed_io.prepare(p,request_id,command,params,epoch)
    tmp = workspace / f'request_{request_id}.tmp'
    final = workspace / f'request_{request_id}.json'
    response_path = workspace / f'response_{request_id}.json'
    try:
        tmp.write_text(json.dumps(request), encoding='ascii')
        managed_io.update(p,item,'dispatching')
        os.replace(tmp, final)
        managed_io.update(p,item,'dispatched')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if response_path.exists():
                try:response = json.loads(response_path.read_text(encoding='utf-8-sig'))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    time.sleep(.1);continue
                validate_response(p, request_id, response)
                if epoch and response.get('runtime_epoch')!=epoch:raise ValueError('Response runtime epoch mismatch')
                managed_io.atomic(workspace/f'evidence_{request_id}.json',{'request':request,'response':response})
                managed_io.update(p,item,'completed' if response.get('success') else 'rejected',response=response)
                if not response.get('success'):raise RuntimeError(str(response.get('error')))
                return response
            time.sleep(.05)
        raise TimeoutError(f'Outcome unknown: {command}, request {request_id}; inspect transactions before retry')
    except Exception as exc:
        if item['phase'] not in ('completed','rejected'):
            managed_io.update(p,item,'unknown' if item['phase'] in ('dispatching','dispatched') else 'not_sent',error=str(exc))
        raise

def handshake(p):
    if p.get('revision')==managed_io.MANAGED_REVISION:
        import lifecycle
        return lifecycle.ensure_connected(p)
    raise ValueError("Wrong release")

def direct_handshake(p):
    """No startup recursion or implicit restart; lifecycle owns attachment."""
    probe=dict(p,_lifecycle_probe=True)
    ping=exchange(probe,'application.ping',timeout=3)
    version=exchange(probe,'application.get_version',timeout=3)
    if ping['data'].get('script_version')!=p['revision']:raise ValueError('Stale script')
    return {'ping':ping,'version':version}

def stdio(p):
    import lifecycle
    names = sorted(managed_io.READ_COMMANDS)
    entries = [
        ('ad26_runtime_status', 'List visible host and session state. No launch.'),
        ('ad26_health', 'Attach to one running AD26 and verify the native bridge.'),
        ('ad26_stop', 'Stop this bound bridge, leaving AD open.'),
        ('ad26_query', 'Read project, component, library or PCB data. BOM and nets may compile.')
    ]
    tools = []
    for name, description in entries:
        schema = dict(type='object', properties={}, additionalProperties=False)
        if name == 'ad26_query':
            schema.update(required=['command'], properties={
                'command': dict(type='string', enum=names), 'params': dict(type='object')})
        tools.append(dict(name=name, description=description, inputSchema=schema))

    def call(name, args):
        if not isinstance(args, dict) or (args and name != 'ad26_query'):
            raise ValueError('Invalid arguments')
        if name == 'ad26_runtime_status':
            return lifecycle.inspect(p)
        if name == 'ad26_health':
            return lifecycle.ensure_managed(p)
        if name == 'ad26_stop':
            if not managed_io.binding(p):
                raise ValueError('No bound session')
            return lifecycle.stop_managed(p)
        if name != 'ad26_query' or set(args) - {'command', 'params'}:
            raise ValueError('Unsupported tool or arguments')
        command, params = args.get('command'), args.get('params', {})
        if command not in names or not isinstance(params, dict):
            raise ValueError('Only catalogued queries are allowed')
        admit_request(26, command, params)
        lifecycle.ensure_managed(p)
        return exchange(p, command, params=params, timeout=45)

    for line in sys.stdin:
        response = dict(jsonrpc='2.0', id=None)
        try:
            req = json.loads(line)
            if 'id' not in req:
                continue
            response['id'] = req['id']
            method = req['method']
            args = req.get('params', {})
            if method == 'initialize':
                result = dict(protocolVersion='2024-11-05', capabilities={'tools': {}},
                              serverInfo=dict(name='altium-ad26-community', version='1.4.0'))
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = dict(tools=tools)
            elif method == 'tools/call':
                try:
                    value = call(args['name'], args.get('arguments', {}))
                    result = dict(content=[dict(type='text', text=json.dumps(value))])
                except Exception as exc:
                    result = dict(isError=True, content=[dict(type='text', text=str(exc))])
            else:
                response['error'] = dict(code=-32601, message='Method not found')
            if 'error' not in response:
                response['result'] = result
        except Exception as exc:
            response['error'] = dict(code=-32600, message=str(exc))
        print(json.dumps(response), flush=True)
