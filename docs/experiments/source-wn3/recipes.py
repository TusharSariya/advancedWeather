"""Opt-in SDK recipes. Importing/running this file performs no service calls.
Install clients separately only after approval. Functions perform remote work when called.
"""
from pathlib import Path

RUN = '2026-08-26T00:00:00Z'  # documentation example, not a coverage assertion
ASSET = 'projects/gcp-public-data-weathernext/assets/weathernext_3_0_0_0p1deg'

def sql(project, dataset):
    # Identifiers cannot be query parameters. Restrict caller configuration.
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]+', project) or not re.fullmatch(r'[A-Za-z0-9_]+', dataset):
        raise ValueError('Invalid project or dataset identifier')
    return f'''WITH sites AS (
      SELECT 'St Johns' site, ST_GEOGPOINT(-52.71,47.56) point UNION ALL
      SELECT 'Whitbourne', ST_GEOGPOINT(-53.55,47.42))
    SELECT s.site,t.init_time,ST_ASTEXT(t.geography) geography,
           f.time,f.hours,f.total_cloud_cover_mean
    FROM `{project}.{dataset}.weathernext_3_0_0_0p1deg` t
    JOIN sites s ON ST_DWITHIN(t.geography,s.point,15000)
    CROSS JOIN UNNEST(t.forecast) f
    WHERE t.init_time=@run AND f.hours IN (1,2,3)
    QUALIFY ROW_NUMBER() OVER(PARTITION BY s.site,f.hours
      ORDER BY ST_DISTANCE(t.geography,s.point),ST_ASTEXT(t.geography))=1
    ORDER BY site,hours'''

def bigquery_summary(project, dataset, location, maximum_bytes, execute=False):
    from google.cloud import bigquery
    if maximum_bytes <= 0: raise ValueError('positive approved byte cap required')
    client=bigquery.Client(project=project)
    config=bigquery.QueryJobConfig(use_legacy_sql=False, dry_run=not execute,
        use_query_cache=False, maximum_bytes_billed=maximum_bytes,
        query_parameters=[bigquery.ScalarQueryParameter('run','TIMESTAMP',RUN)])
    job=client.query(sql(project,dataset),job_config=config,location=location)
    if not execute:return job.total_bytes_processed
    return [dict(row) for row in job.result(page_size=100,timeout=60)]

def ee_rows(project):
    import ee
    ee.Initialize(project=project)
    sites=ee.FeatureCollection([
        ee.Feature(ee.Geometry.Point([-52.71,47.56]),{'site':'St Johns'}),
        ee.Feature(ee.Geometry.Point([-53.55,47.42]),{'site':'Whitbourne'})])
    collection=ee.ImageCollection(ASSET).filter(ee.Filter.eq('start_time',RUN)).filter(ee.Filter.inList('forecast_hour',[1,2,3]))
    def sample(image):
        image=ee.Image(image)
        features=image.select('total_cloud_cover_mean').reduceRegions(
            collection=sites,reducer=ee.Reducer.first().setOutputs(['total_cloud_cover_mean']),scale=11132)
        return features.map(lambda f: f.set(image.toDictionary(
            ['start_time','end_time','forecast_hour','ingestion_time_utc'])))
    # Server-side List.map can contain FeatureCollections; flatten afterwards.
    return ee.FeatureCollection(collection.toList(3).map(sample)).flatten()

def earth_engine_summary(project):
    return ee_rows(project).getInfo()  # computed GeoJSON-like dictionary, not ee objects

def earth_engine_export(project, bucket):
    import ee
    rows=ee_rows(project)
    task=ee.batch.Export.table.toCloudStorage(collection=rows,
        description='wn3_two_sites',bucket=bucket,fileNamePrefix='wn3/two_sites',
        fileFormat='CSV',selectors=['site','total_cloud_cover_mean','start_time','end_time','forecast_hour','ingestion_time_utc'])
    task.start()
    return task  # caller polls task.status(); do not launch another export on timeout

def canonical(project, statistics=False):
    import numpy as np
    import obstore
    import xarray as xr
    import zarr
    bucket='weathernext_3_0_0_statistics' if statistics else 'weathernext_3_0_0_ensembles'
    options={} if statistics else {'client_options':{'default_headers':{'x-goog-user-project':project}}}
    store=obstore.store.GCSStore(bucket=bucket,prefix='zarr/predictions.zarr',**options)
    ds=xr.open_zarr(zarr.storage.ObjectStore(store,read_only=True),group='res_0p1',
        consolidated=True,chunks=None,decode_timedelta=True)
    run=ds.sel(init_time=np.datetime64(RUN.removesuffix('Z')))
    if not bool(run.is_processed.values) or np.isnat(run.max_lead_hours.values) or run.max_lead_hours.values < np.timedelta64(3,'h'):
        raise ValueError('Run not ready')
    variable='total_cloud_cover_mean' if statistics else 'total_cloud_cover'
    result=run[[variable]].sel(lead_time=[np.timedelta64(h,'h') for h in [1,2,3]])
    result=result.sel(lat=xr.DataArray([47.56,47.42],dims='site'),
        lon=xr.DataArray(np.array([-52.71,-53.55])%360,dims='site'),method='nearest')
    if not statistics:result=result.sel(sample=7)
    result=result.load()
    if bool(result[variable].isnull().any()):raise ValueError('Incomplete cells')
    return result  # xarray Dataset with native coordinates/attributes, not JSON

def object_bytes(project,bucket,name,maximum_bytes,start=None,end=None):
    from google.cloud import storage
    client=storage.Client(project=project)
    blob=client.bucket(bucket,user_project=project).get_blob(name)
    if blob is None:raise FileNotFoundError(name)
    length=int(blob.size) if start is None else end-start+1
    if length > maximum_bytes:raise ValueError('Transfer exceeds approved cap')
    return blob.download_as_bytes(start=start,end=end,if_generation_match=int(blob.generation))

if __name__=='__main__':
    print('No requests made. Read API.md; functions require explicit invocation and separate access/spend approval.')
