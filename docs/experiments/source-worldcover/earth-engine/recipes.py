"""Explicit opt-in SDK recipe. Default execution is offline."""
def sample(project, longitude=-52.71, latitude=47.56):
    import ee
    ee.Initialize(project=project)
    image=ee.ImageCollection('ESA/WorldCover/v200').first().select('Map')
    return image.reduceRegion(reducer=ee.Reducer.first(),geometry=ee.Geometry.Point([longitude,latitude]),scale=10).getInfo()
if __name__=='__main__': print('Offline. Read access and billing requirements before invoking sample.')
