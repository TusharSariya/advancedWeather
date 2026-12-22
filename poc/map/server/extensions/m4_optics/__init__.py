"""Read-only optics preview. No raw import, identifiers or query echo."""
import ipaddress
from urllib.parse import urlsplit
import os
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ...m4.optics import view
except ImportError:  # app.py launched directly
    from m4.optics import view

VERSION = 1
router = APIRouter()


@router.get('/evidence')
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
    try:
        return view()
    except Exception:
        return JSONResponse({'error': 'MISSING_EXPIRED_OR_UNQUALIFIED', 'rows': []}, status_code=404)

@router.get('/cams')
def cams():
    from m4.optics.cams import view
    try:return view()
    except Exception:return JSONResponse({'error':'CAMS_UNAVAILABLE','frames':[]},status_code=404)
