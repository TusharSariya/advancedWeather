"""Opt-in WN3 SDK recipes; import/default execution makes no service request."""
RUN = '2026-08-26T00:00:00Z'  # documentation example, coverage unverified
ASSET = 'projects/gcp-public-data-weathernext/assets/weathernext_3_0_0_0p1deg'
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


if __name__ == '__main__':
    print('No requests made. Read README.md before explicitly invoking functions.')
