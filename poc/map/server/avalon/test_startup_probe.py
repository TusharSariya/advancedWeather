"""Opt-in local startup probe. Prints only timings, sizes, and aggregate coverage."""
import cProfile
import hashlib
import ipaddress
import json
import os
import pstats
import stat
from pathlib import Path
import sqlite3
import sys
from time import perf_counter
from urllib.parse import urlsplit


def immutable_sqlite():
    connect = sqlite3.connect

    def immutable(database, *args, **kwargs):
        uri = str(database)
        if not uri.startswith('file:'):
            uri = Path(uri).resolve().as_uri()
        uri = uri.split('?')[0]
        kwargs['uri'] = True
        return connect(uri + '?mode=ro&immutable=1', *args, **kwargs)

    sqlite3.connect = immutable

    def unchanged_mode(path, mode, *args, **kwargs):
        # Legacy readers may request a redundant chmod on the campaign.
        if stat.S_IMODE(os.stat(path).st_mode) != mode:
            raise RuntimeError('File mode change blocked')

    os.chmod = unchanged_mode

    def loopback_only(event, args):
        if event == 'socket.getaddrinfo' and args[0] not in ('127.0.0.1', '::1', None):
            raise RuntimeError('Non-loopback resolution blocked')
        if event == 'socket.connect':
            address = args[1]
            if not isinstance(address, tuple) or not ipaddress.ip_address(address[0]).is_loopback:
                raise RuntimeError('Non-loopback connection blocked')

    sys.addaudithook(loopback_only)


def main():
    from poc.map.server.app import create_app
    from m4.cache import CAMPAIGN_CACHE

    package = Path(os.environ.get('M3_STORE', Path.home() / '.advancedWeather' / 'm3'))
    paths = (CAMPAIGN_CACHE, package / 'catalogue.sqlite3')

    def signature():
        result = []
        for path in paths:
            assert not path.with_name(path.name + '-wal').exists(), 'Need checkpointed stores'
            metadata = path.stat()
            result.append((metadata.st_ino, metadata.st_size, metadata.st_mtime_ns,
                           metadata.st_ctime_ns))
        return result

    before = signature()
    immutable_sqlite()
    app = create_app()
    if sys.argv[1] == 'serve':
        import uvicorn
        uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), access_log=False)
        assert signature() == before, 'Retained stores changed during the probe'
        return

    from fastapi import Request

    def measure(path):
        parsed = urlsplit(path)
        request = Request(dict(type='http', path=parsed.path, method='GET',
                               client=('127.0.0.1', 0), server=('127.0.0.1', 8000),
                               scheme='http', headers=[], query_string=parsed.query.encode()))
        route = next(r for r in app.routes if r.path == parsed.path and 'GET' in r.methods)
        start = perf_counter()
        response = route.endpoint(request, **dict(request.query_params))
        elapsed = perf_counter() - start
        data = json.loads(response.body)
        return response, data, elapsed

    for iteration in range(4):
        if sys.argv[1] == 'profile' and iteration < 2:
            profiler = cProfile.Profile()
            response, data, elapsed = profiler.runcall(measure, '/timeline')
            pstats.Stats(profiler).sort_stats('cumulative').print_stats(24)
        else:
            response, data, elapsed = measure('/timeline')
        print(json.dumps(dict(iteration=iteration, seconds=round(elapsed, 3),
                              bytes=len(response.body), steps=len(data['steps']),
                              records=len(data['records']))), flush=True)
        assert data['records'] and len(data['steps']) > 2 and 'why' not in data
        if iteration == 0 and sys.argv[1] == 'compare':
            data.pop('now')
            data.pop('cutoff')
            _, point, _ = measure('/profile?model=wn&field=wind')
            point.pop('expires')
            from .range_cache import catalogue

            points = [record for record in catalogue()['records'] if 'pointValues' in record]
            assert points
            for label, payload in [('timeline', data), ('townWind', point), ('cataloguePoints', points)]:
                digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
                print(json.dumps(dict(payload=label, comparisonDigest=digest)), flush=True)
    assert signature() == before, 'Retained stores changed during the probe'


if __name__ == '__main__':
    main()
