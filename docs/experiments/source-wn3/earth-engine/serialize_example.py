"""Generate actual SDK expression fixtures offline using packaged EE test algorithms.
Requires earthengine-api in an isolated temporary environment. Network is blocked.
"""
import json,socket
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent

def blocked(*args,**kwargs):raise RuntimeError('Network forbidden in fixture generation')

def main():
    import ee
    from ee.apitestcase import ApiTestCase
    import recipes
    with patch.object(socket.socket,'connect',blocked),patch.object(socket,'create_connection',blocked):
        case=ApiTestCase();case.setUp()
        try:
            with patch.object(ee,'Initialize',lambda **kw:None):
                rows=recipes.ee_rows('example-project')
            expression=ee.serializer.encode(rows,for_cloud_api=True)
            task=ee.batch.Export.table.toCloudStorage(collection=rows,description='wn3_two_sites',bucket='example-export-bucket',fileNamePrefix='wn3/two_sites',fileFormat='CSV',selectors=['site','total_cloud_cover_mean','start_time','end_time','forecast_hour','ingestion_time_utc'])
            export=dict(task.config)
            export['expression']=ee.serializer.encode(export['expression'],for_cloud_api=True)
            path=ROOT/'examples.json'
            examples=[e for e in json.loads(path.read_text()) if e['direction'] != 'request']
            examples += [{'id':'compute_request','operationId':'earthengine_projects_value_compute','method':'post','direction':'request','mediaType':'application/json','value':{'expression':expression}},{'id':'export_request','operationId':'earthengine_projects_table_export','method':'post','direction':'request','mediaType':'application/json','value':export}]
            path.write_text(json.dumps(examples,indent=2,sort_keys=True)+'\n')
            print('PASS offline EE expression generation',ee.__version__)
        finally:case.tearDown()

if __name__=='__main__':main()
