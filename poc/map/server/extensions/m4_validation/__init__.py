"""Read-only fictional preview. No raw import, identifiers or query echo."""
import ipaddress
import os
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ...m4.validation import Store, PersistentStore
except ImportError:  # app.py launched directly
    from m4.validation import Store, PersistentStore

VERSION = 1
router = APIRouter()


@router.get('/quality')
def quality(request: Request):
    try:
        allowed = request.client and ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        allowed = False
    if not allowed:
        return JSONResponse({'error': 'LOOPBACK_ONLY'}, status_code=403)
    if request.query_params:
        return JSONResponse({'error': 'QUERY_NOT_SUPPORTED'}, status_code=400)
    path = os.environ.get('M4_VALIDATION_STORE')
    if not path or not Path(path).is_file():
        return JSONResponse({'error': 'STORE_NOT_CONFIGURED'}, status_code=404)
    store = None
    try:
        store = PersistentStore(path)
        now = datetime.now(timezone.utc).isoformat()
        return store.view(now, now)
    except Exception:
        return JSONResponse({'error': 'STORE_UNAVAILABLE'}, status_code=404)
    finally:
        if store:
            store.close()
