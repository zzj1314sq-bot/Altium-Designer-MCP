"""Exercise stdio and negative admission without contacting AD."""
from pathlib import Path
import json
import subprocess
import sys


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def main(dest):
    catalog = json.loads(Path(__file__).with_name('catalog.json').read_text(encoding='utf-8'))
    config = json.loads((dest / 'mcp-ad26.fragment.json').read_text(encoding='utf-8'))
    server = config['mcpServers']['altium-ad26']
    require(Path(server['command']) == dest / '.venv/Scripts/python.exe' and
            server['args'] == ['-I', str(dest / 'entry.py')], 'Unexpected server entry')
    public = 'ad26_query' in catalog['tools']
    tool = catalog['tools'][-1]
    calls = [('initialize', {'protocolVersion':'2024-11-05', 'capabilities':{},
                              'clientInfo':{'name':'offline', 'version':'1'}}),
             ('notifications/initialized', {}), ('tools/list', {}), ('ping', {}),
             ('tools/call', dict(name=tool, arguments={'command':'offline.invalid'}))]
    if public:
        calls.append(('tools/call', dict(name=tool, arguments={'command':'project.close'})))
    rows = []
    for i, (method, params) in enumerate(calls):
        req = dict(jsonrpc='2.0', method=method, params=params)
        if i != 1:
            req['id'] = i
        rows.append(json.dumps(req))
    proc = subprocess.run([server['command'], *server['args']], input='\n'.join(rows)+'\n',
                          capture_output=True, text=True, timeout=15)
    require(proc.returncode == 0, proc.stderr)
    messages = [json.loads(row) for row in proc.stdout.splitlines()]
    require([row['id'] for row in messages] == [i for i in range(len(rows)) if i != 1], 'Bad IDs')
    tools = messages[1]['result']['tools']
    require([t['name'] for t in tools] == catalog['tools'], 'Tool drift')
    require(messages[0]['result']['protocolVersion'] == '2024-11-05'
            and messages[2]['result'] == {}, 'Failed handshake or ping')
    if public:
        enum = tools[-1]['inputSchema']['properties']['command']['enum']
        require(set(enum) == set(catalog['commands']) - {'application.stop_server'}, 'Query drift')
    for row in messages[3:]:
        require('error' in row or row.get('result', {}).get('isError'), 'Unexpected admission')
    print('PASS', catalog['revision'], len(tools), 'tools, offline stdio and rejection cases')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
