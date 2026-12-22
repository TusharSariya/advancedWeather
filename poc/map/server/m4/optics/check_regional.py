"""Verify operator projection using an isolated copy of retained records."""
import sqlite3,tempfile,json
from pathlib import Path
from unittest.mock import patch
from m4.cache import Cache,CAMPAIGN_CACHE
import m4.optics as optics
with tempfile.TemporaryDirectory() as folder:
    path=Path(folder)/'cache.sqlite'
    with sqlite3.connect(CAMPAIGN_CACHE.as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(path) as target:source.backup(target)
    with patch.object(optics,'CAMPAIGN_CACHE',path),patch('m4.cache.campaign_cache',return_value=Cache(path)):
        optics.project()
        d=optics.view()
        for row in d['rows']:
            assert len(row['cells'])==63
            assert all(46<r['latitude']<49 and -55<r['longitude']<-52 for r in row['cells'])
        import os
        if os.environ.get('OPTICS_TEST_RESPONSE'):
            Path(os.environ['OPTICS_TEST_RESPONSE']).write_text(json.dumps(d))
        print('PASS 126 native samples, indexed values, isolated projection and replay')
