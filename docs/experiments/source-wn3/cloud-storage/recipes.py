"""Opt-in WN3 SDK recipes; import/default execution makes no service request."""
RUN = '2026-08-26T00:00:00Z'  # documentation example, coverage unverified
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


if __name__ == '__main__':
    print('No requests made. Read README.md before explicitly invoking functions.')
