"""Explicit manual CLI. No HTTP connection unless --live is supplied."""
import argparse
import http.client
import os
from pathlib import Path
import signal
import time
from urllib.parse import urlsplit
from m3.capture import capture, dry_manifest
from m3.packages import PackageStore, canonical

REMAINING_BYTES = 33554432

def transport(url, deadline):
    global REMAINING_BYTES
    p = urlsplit(url)
    remaining = deadline-time.monotonic()
    if remaining <= 0: raise TimeoutError('deadline')
    connection = http.client.HTTPSConnection(p.hostname, timeout=remaining)
    try:
        connection.request('GET', p.path, headers={'User-Agent':'advancedWeather-M3-single-manual-capture/1.0'})
        response = connection.getresponse()
        length = response.getheader('Content-Length')
        if length is None or not length.isdigit() or int(length) > REMAINING_BYTES:
            raise ValueError('unbounded or excessive response length')
        expected = int(length)
        def chunks():
            global REMAINING_BYTES
            consumed = 0
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0: raise TimeoutError('deadline')
                if connection.sock: connection.sock.settimeout(remaining)
                if consumed == expected: break
                chunk = response.read1(min(16384, REMAINING_BYTES, expected-consumed))
                if not chunk: raise ValueError('incomplete response')
                consumed += len(chunk)
                REMAINING_BYTES -= len(chunk)
                yield chunk
        return response.status, chunks(), connection.close
    except BaseException:
        connection.close()
        raise

def review(files):
    for name,data in files.items():
        print(name, data.decode('utf-8'), flush=True)
    return input('Confirm unchanged #364 rights and free ad hoc service: type CONFIRM: ') == 'CONFIRM'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if not args.live:
        print(canonical(dry_manifest()))
        return
    os.umask(0o077)
    store = PackageStore(Path(os.environ.get('M3_STORE', Path.home()/'.advancedWeather'/'m3')))
    # Persistent exclusive marker prohibits another live attempt after any failure.
    # A cached package remains readable without any fetch or marker rewrite.
    def once(url, deadline):
        nonlocal marked
        if not marked:
            with (store.root/'capture-20261222-00.attempt').open('x') as out:
                out.write('one manual session started\n')
            marked = True
        return transport(url, deadline)
    marked = False
    def expired(signum, frame): raise TimeoutError('session exceeded 180 seconds')
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(180)
    try:
        result = capture(store, once, review_terms=review)
        print(canonical({'packageId':result['id'], 'manifest':result['manifest'], 'networkAttempted':marked}))
    finally:
        signal.alarm(0)
if __name__ == '__main__': main()
