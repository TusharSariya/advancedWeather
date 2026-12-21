"""Offline by default. Local reader recipe requires separately installed Rasterio."""
def read_local(path, longitude, latitude):
    from pathlib import Path
    if not Path(path).is_file(): raise FileNotFoundError(path)
    import rasterio
    with rasterio.open(path) as dataset:
        if str(dataset.crs)!='EPSG:4326': raise ValueError('Unexpected CRS')
        row,col=dataset.index(longitude,latitude)
        if not (0<=row<dataset.height and 0<=col<dataset.width): raise ValueError('Outside tile')
        value=dataset.read(1,window=((row,row+1),(col,col+1)),masked=True)
        return {'value':None if value.mask.any() else int(value[0,0]),'crs':str(dataset.crs),'tags':dataset.tags(),'nodata':dataset.nodata}
if __name__=='__main__': print('Offline recipe. Pass an already downloaded local tile to read_local.')
