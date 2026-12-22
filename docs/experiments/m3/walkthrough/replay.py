"""Offline clean archive verification. Requires pre-cached dependencies and retained store."""
import pathlib, subprocess, tempfile, tarfile, io, time, urllib.request, socket
root = pathlib.Path(__file__).resolve().parents[4]
if not (pathlib.Path.home()/'.advancedWeather/m3').is_dir():
    raise SystemExit('Missing retained package; no acquisition is authorized')
def run(args, cwd):
    print('$ '+' '.join(args), flush=True)
    subprocess.run(args, cwd=cwd, check=True)
with tempfile.TemporaryDirectory(prefix='m3-397-clean-') as temp:
    dest=pathlib.Path(temp)
    data=subprocess.check_output(['git','archive','HEAD'],cwd=root)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive: archive.extractall(dest,filter='data')
    print('Base '+subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),flush=True)
    for cmd in [['node','--version'],['npm','--version'],['python3.14','--version'],['python3','--version'],['python3.14','-m','venv','poc/map/server/.venv'],['uv','pip','install','--offline','--python','poc/map/server/.venv/bin/python','-r','poc/map/server/requirements.lock'],['npm','ci','--offline','--prefix','poc/map/web','--no-audit','--no-fund']]: run(cmd,dest)
    for cmd in [['python3','-B','-m','unittest','poc.map.server.m3.audit.test_audit','-v'],['python3','-B','-m','poc.map.server.m3.audit'],['python3','-B','docs/experiments/m3/ledger/proof.py'],['python3','-B','docs/experiments/m3/ledger/proof.py','--real'],['poc/map/server/.venv/bin/python','-m','docs.experiments.m3.options.extract'],['python3','-B','docs/experiments/33-trip-options/proof.py'],['python3','-B','docs/experiments/33-trip-options/integration.py']]: run(cmd,dest)
    for port,script in [(49393,'poc/map/web/src/extensions/m3-selection/check.mjs'),(49394,'poc/map/web/src/extensions/m3-options/check.mjs'),(49395,'poc/map/e2e/m3/faults/check.mjs')]:
        with socket.socket() as probe: probe.bind(('127.0.0.1',port))
        server=subprocess.Popen(['python3','-B','poc/map/run.py','--port',str(port)],cwd=dest)
        try:
            for attempt in range(120):
                if server.poll() is not None: raise RuntimeError('owned server exited')
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=1): break
                except OSError: time.sleep(1)
            else: raise RuntimeError('startup timeout')
            run(['node',script],dest)
        finally: server.terminate(); server.wait(timeout=10)
    for f in [dest/'poc/map/web/vite.config.ts',*(dest/'poc/map/e2e/m2').glob('*.ts')]:
        f.write_text(f.read_text().replace('127.0.0.1:8000','127.0.0.1:48961').replace('--port 8000','--port 48961').replace('49303','48962'))
    run(['poc/map/web/node_modules/.bin/playwright','test','-c','poc/map/e2e/m2/playwright.config.ts'],dest)
    run(['node','--experimental-strip-types','--test','poc/map/e2e/m2/adapter.test.mjs','poc/map/web/src/extensions/conformance.test.mjs'],dest)
print('PASS clean replay; owned archive removed',flush=True)
