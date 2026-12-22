"""Build, validate and serve the synthetic map on loopback."""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basemap-dir', type=Path, help='Optional private retained basemap directory')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--scene-dir', type=Path, default=ROOT / 'poc/map/scene/output')
    args = parser.parse_args()
    try:
        if not 1 <= args.port <= 65535:
            raise ValueError('port must be between 1 and 65535')
        python = ROOT / 'poc/map/server/.venv/bin/python'
        npm = shutil.which('npm')
        if not python.exists() or not npm or not (ROOT / 'poc/map/web/node_modules').is_dir():
            raise ValueError('missing prerequisite: follow poc/map/README.md installation steps')
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', args.port))
        scene = args.scene_dir.resolve()
        command = [str(python), '-B', 'poc/map/scene/generate.py', str(scene)]
        subprocess.run(command + (['--verify'] if scene.exists() else []), cwd=ROOT, check=True)
        subprocess.run([npm, 'run', 'build'], cwd=ROOT / 'poc/map/web', check=True)
        print(f'Open http://127.0.0.1:{args.port}/ (forecast map). Stop: Ctrl-C.', flush=True)
        os.environ['PYTHONPATH'] = str(ROOT / 'poc/map/server')
        if args.basemap_dir:
            os.environ['WEATHER_BASEMAP_DIR'] = str(args.basemap_dir.resolve())
        os.chdir(ROOT)
        os.execv(str(python), [str(python), '-B', '-m', 'poc.map.server.app', '--scene-dir', str(scene), '--port', str(args.port)])
    except KeyboardInterrupt:
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'Startup failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
