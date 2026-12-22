"""Offline component harness; only ephemeral, explicitly opted-in fictional data."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from extensions.m4_validation import router

parser = argparse.ArgumentParser()
parser.add_argument('--opt-in-fictional', action='store_true')
args = parser.parse_args()
if not args.opt_in_fictional:
    parser.error('explicit fictional opt-in required')
root = Path(__file__).resolve().parents[5]
with tempfile.TemporaryDirectory() as directory:
    os.environ['M4_VALIDATION_STORE'] = str(Path(directory) / 'fictional.sqlite')
    subprocess.run([sys.executable, '-B', '-m', 'm4.validation', '--store', os.environ['M4_VALIDATION_STORE'], '--opt-in-fictional', 'seed'], check=True)
    app = FastAPI()
    app.include_router(router, prefix='/api/extensions/v1/m4_validation')
    assets = root / 'poc/map/web/dist/assets'
    app.mount('/assets', StaticFiles(directory=assets), name='assets')
    bundle = next(assets.glob('m4-validation-*.js')).name
    @app.get('/')
    def page():
        return HTMLResponse('<!doctype html><meta name="viewport" content="width=device-width"><main></main><script type="module">import feature from "/assets/' + bundle + '";feature.activate({panel(p){p.mount(document.querySelector("main"));}});</script>')
    uvicorn.run(app, host='127.0.0.1', port=49573, access_log=False)
