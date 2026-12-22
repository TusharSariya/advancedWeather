"""Read-only fictional preview. No raw import, identifiers or query echo."""
import ipaddress
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ...m4.validation import Store
except ImportError:  # app.py launched directly
    from m4.validation import Store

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
    # Empty means unknown. The endpoint never auto-imports or loads personal files.
    return Store().view('2026-12-23T01:00:00Z', '2026-12-23T01:00:00Z')
