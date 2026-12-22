"""Only built-in fictional records can be seeded; no file/raw import option."""
import argparse
from datetime import datetime, timedelta, timezone
from . import PersistentStore, InvalidRecord


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--store', required=True)
    parser.add_argument('--opt-in-fictional', action='store_true')
    parser.add_argument('action', choices=['seed', 'view', 'withdraw', 'delete'])
    parser.add_argument('--id', type=int)
    args = parser.parse_args()
    if not args.opt_in_fictional:
        parser.error('explicit fictional opt-in required')
    store = None
    try:
        store = PersistentStore(args.store)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        if args.action == 'seed':
            for ident, site in enumerate(('COAST-A', 'INLAND-B'), 1):
                store.put(dict(synthetic=True, consent=True, id=ident, subject=ident, event=1,
                               site=site, kind='camera', valid=now.isoformat(), receipt=now.isoformat(),
                               expires=(now + timedelta(days=1)).isoformat(), clock_error=0.5,
                               health='ok', outcome='success', configuration='synthetic-fixed-1'))
        elif args.action in ('withdraw', 'delete'):
            if args.id is None:
                raise InvalidRecord()
            getattr(store, args.action)(args.id)
        print(store.export(now.isoformat(), now.isoformat()))
    except Exception:
        parser.exit(1, 'validation operation rejected\n')
    finally:
        if store:
            store.close()


if __name__ == '__main__':
    main()
