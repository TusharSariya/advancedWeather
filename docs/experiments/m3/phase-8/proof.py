"""Offline clean archive verification. Requires pre-cached dependencies and retained store."""
import pathlib, subprocess, tempfile, tarfile, io, time, urllib.request, socket
root = pathlib.Path(__file__).resolve().parents[4]
if not (pathlib.Path.home()/'.advancedWeather/m3').is_dir():
    raise SystemExit('Missing retained package; no acquisition is authorized')
def run(args, cwd):
    print('$ '+' '.join(args), flush=True)
    subprocess.run(args, cwd=cwd, check=True)
with tempfile.TemporaryDirectory(prefix='m3-362-clean-') as temp:
    dest=pathlib.Path(temp)
    data=subprocess.check_output(['git','archive','HEAD'],cwd=root)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive: archive.extractall(dest,filter='data')
    print('Base '+subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),flush=True)
    for cmd in [['node','--version'],['npm','--version'],['python3.14','--version'],['python3','--version'],['python3.14','-m','venv','poc/map/server/.venv'],['uv','pip','install','--offline','--python','poc/map/server/.venv/bin/python','-r','poc/map/server/requirements.lock'],['npm','ci','--offline','--prefix','poc/map/web','--no-audit','--no-fund']]: run(cmd,dest)
    for cmd in [['python3','-B','-m','unittest','poc.map.server.m3.audit.test_audit','-v'],['python3','-B','-m','poc.map.server.m3.audit'],['python3','-B','docs/experiments/m3/ledger/proof.py'],['python3','-B','docs/experiments/m3/ledger/proof.py','--real'],['poc/map/server/.venv/bin/python','-m','docs.experiments.m3.options.extract'],['python3','-B','docs/experiments/33-trip-options/proof.py'],['python3','-B','docs/experiments/33-trip-options/integration.py']]: run(cmd,dest)
    run(['python3','-B','docs/experiments/m3/phase-7/proof.py'],dest)
    for path in [dest/'poc/map/web/src/extensions/m3-selection/check.mjs',dest/'poc/map/web/src/extensions/m3-options/check.mjs',dest/'poc/map/e2e/m3/faults/check.mjs']:
        path.write_text(path.read_text().replace('49393','49362').replace('49394','49362').replace('49395','49362'))
    options = dest/'poc/map/web/src/extensions/m3-options/check.mjs'
    assert options.read_text().count('    console.log("PASS production", width);') == 1, 'upstream options hook changed'
    options.write_text(options.read_text().replace('    console.log("PASS production", width);', '\n'.join([
        '    await page.getByLabel("Additional wait").selectOption("0");',
        '    await page.getByText("No supported recommendation:", { exact: false }).waitFor();',
        '    await page.waitForFunction(() => Array.from(document.querySelectorAll(\'[data-trip-option="Wait then leave"] p\')).some(p => /21:30[^·]* · Schedule eligible ·/.test(p.textContent)));',
        '    assert.equal(await page.locator("[data-trip-option]").count(), 3);',
        '    console.log("PASS delay reset production", width);'
    ])))
    for port,script in [(49362,'poc/map/web/src/extensions/m3-selection/check.mjs'),(49362,'poc/map/web/src/extensions/m3-options/check.mjs'),(49362,'poc/map/e2e/m3/faults/check.mjs')]:
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1',port))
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
