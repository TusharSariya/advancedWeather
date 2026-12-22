"""Read-only fictional preview. No raw import, identifiers or query echo."""
import ipaddress
from urllib.parse import urlsplit
import os
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ...m4.validation import read_view
except ImportError:  # app.py launched directly
    from m4.validation import read_view

VERSION = 1
router = APIRouter()


@router.get('/quality')
def quality(request: Request):
    try:
        host = request.headers.get('host', '')
        parsed = urlsplit('http://' + host)
        local_host = parsed.hostname in ('localhost', '127.0.0.1', '::1')
        origin = request.headers.get('origin')
        same_origin = origin is None or origin == f'{request.url.scheme}://{host}'
        allowed = request.client and ipaddress.ip_address(request.client.host).is_loopback and local_host and same_origin
    except ValueError:
        allowed = False
    if not allowed:
        return JSONResponse({'error': 'LOOPBACK_ONLY'}, status_code=403)
    if request.query_params:
        return JSONResponse({'error': 'QUERY_NOT_SUPPORTED'}, status_code=400)
    path = os.environ.get('M4_VALIDATION_STORE')
    if not path or not Path(path).is_file():
        return JSONResponse({'error': 'STORE_NOT_CONFIGURED'}, status_code=404)
    try:
        now = datetime.now(timezone.utc).isoformat()
        return read_view(path, now, now)
    except Exception:
        return JSONResponse({'error': 'STORE_UNAVAILABLE'}, status_code=404)
