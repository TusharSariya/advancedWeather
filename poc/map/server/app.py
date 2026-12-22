"""Read-only localhost scene API. No generation or external IO at request time."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException

MAP = Path(__file__).resolve().parent.parent
CONTRACT = json.loads((MAP / 'scene/manifest.example.json').read_text())


class SceneError(Exception):
    def __init__(self, code):
        self.code = code


def create_app(scene_dir=None, *, api_only=False, web_dir=None):
    directory = Path(scene_dir or os.environ.get('WEATHER_SCENE_DIR', MAP / 'scene/output'))
    web = Path(web_dir or MAP / 'web/dist').resolve()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(SceneError)
    async def scene_error(request, exc):
        return JSONResponse({'error': {'code': exc.code}}, status_code=503)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        code = 'NOT_FOUND' if exc.status_code == 404 else 'METHOD_NOT_ALLOWED'
        return JSONResponse({'error': {'code': code}}, status_code=exc.status_code)

    def manifest():
        try:
            raw = (directory / 'manifest.json').read_bytes()
            value = json.loads(raw)
            # Frozen v1 contract checks every field, URL, index and timestamp.
            if json.dumps(value, sort_keys=True) != json.dumps(CONTRACT, sort_keys=True):
                raise ValueError()
        except (OSError, ValueError, UnicodeError):
            raise SceneError('INVALID_MANIFEST') from None
        return raw, value

    @app.get('/api/v1/scenes/newfoundland-evening')
    def get_manifest():
        raw, _ = manifest()
        return Response(raw, media_type='application/json')

    @app.get('/api/v1/scenes/newfoundland-evening-v1/frames/{index}')
    def get_frame(index: str):
        if index not in {str(i) for i in range(19)}:
            raise HTTPException(404)
        _, value = manifest()
        frame = value['frames'][int(index)]
        path = directory / f'{index}.bin'
        try:
            if path.is_symlink():
                raise SceneError('INVALID_FRAME')
            body = path.read_bytes()
        except OSError:
            raise SceneError('FRAME_UNAVAILABLE') from None
        if (len(body) != frame['byte_count']
                or any(v > 100 and v != 255 for v in body[:65536])
                or any(v not in (0, 1, 255) for v in body[65536:])
                or hashlib.sha256(body).hexdigest() != frame['sha256']):
            raise SceneError('INVALID_FRAME')
        return Response(body, media_type='application/octet-stream', headers={
            'X-Scene-Id': value['scene_id'],
            'X-Frame-Index': index,
            'X-Valid-UTC': frame['valid_utc'],
            'ETag': f'"{frame["sha256"]}"',
        })

    if __package__:
        from .extensions import register_extensions
    else:
        from extensions import register_extensions
    register_extensions(app)

    @app.get('/{path:path}')
    def static(path: str):
        if api_only or path == 'api' or path.startswith('api/'):
            raise HTTPException(404)
        target = (web / (path or 'index.html')).resolve()
        if not target.is_relative_to(web) or not target.is_file():
            raise HTTPException(404)
        return FileResponse(target)

    return app


if __name__ == '__main__':
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene-dir', type=Path)
    parser.add_argument('--api-only', action='store_true')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(create_app(args.scene_dir, api_only=args.api_only),
                host='127.0.0.1', port=args.port)
