"""Optional read-only routers discovered before static fallback."""
import importlib
import logging
from pathlib import Path
from fastapi import APIRouter


def register_extensions(app):
    features = []
    for path in sorted(Path(__file__).parent.iterdir()):
        if not path.is_dir() or not (path / '__init__.py').is_file() or path.name.startswith('_'):
            continue
        try:
            module = importlib.import_module(f'{__name__}.{path.name}')
            if module.VERSION != 1 or not isinstance(module.router, APIRouter):
                raise ValueError('Unsupported extension')
            if any(set(route.methods or ()) - {'GET', 'HEAD'} for route in module.router.routes):
                raise ValueError('Only read-only routes allowed')
            app.include_router(module.router, prefix=f'/api/extensions/v1/{path.name}')
            features.append({'id': path.name, 'version': 1})
        except Exception:
            logging.getLogger(__name__).exception('Optional extension failed: %s', path.name)

    @app.get('/api/extensions/v1')
    def registry():
        return {'version': 1, 'features': features}
