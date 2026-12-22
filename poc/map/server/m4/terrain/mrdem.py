"""Inspect retained native MRDEM cells; no interpolation, fetch or datum conversion."""
import json
import math
from .geometry import selection, destination, inside_ring
from .retained import read


def finite(value):
    return not isinstance(value,bool) and isinstance(value,(int,float)) and math.isfinite(value)


def decode(payload, site, resolution=30):
    data=json.loads(payload)
    if data.get('schemaVersion')!=1 or data.get('site')!=site or data.get('crs')!='EPSG:3979' or data.get('units')!='m' or data.get('resolutionMetres')!=resolution:
        raise ValueError('MRDEM metadata')
    width,height=data['width'],data['height']
    if type(width) is not int or type(height) is not int or not 1<=width<=401 or not 1<=height<=401:
        raise ValueError('MRDEM dimensions')
    transform=data['transform']
    if set(transform)!={'x0','dx','rx','y0','ry','dy'} or not all(finite(v) for v in transform.values()) or transform['dx']!=resolution or transform['dy']!=-resolution or transform['rx']!=0 or transform['ry']!=0:
        raise ValueError('MRDEM native affine')
    if not isinstance(data['datum'],str) or not data['datum']:
        raise ValueError('MRDEM datum')
    values,mask,vertices=data['values'],data['mask'],data['wgs84Vertices']
    if len(values)!=height or any(len(row)!=width for row in values):
        raise ValueError('MRDEM values shape')
    if mask is not None and (len(mask)!=height or any(len(row)!=width for row in mask) or any(v not in (0,1) for row in mask for v in row)):
        raise ValueError('MRDEM mask shape')
    if len(vertices)!=height+1 or any(len(row)!=width+1 for row in vertices):
        raise ValueError('MRDEM vertices shape')
    if data['nodata'] is not None and not finite(data['nodata']):
        raise ValueError('MRDEM nodata')
    for row in values:
        if any(v is not None and not finite(v) for v in row):raise ValueError('MRDEM nonfinite value')
    for row in vertices:
        if any(len(p)!=2 or not all(finite(v) for v in p) or not -55<=p[0]<=-51 or not 46<=p[1]<=49 for p in row):
            raise ValueError('MRDEM geographic vertices')
    surface=data.get('surfaceValues')
    if surface is not None and (len(surface)!=height or any(len(row)!=width for row in surface) or any(v is not None and not finite(v) for row in surface for v in row)):
        raise ValueError('Surface dimensions/values')
    codes=data.get('sourceCodes')
    if codes is not None and (len(codes)!=height or any(len(row)!=width for row in codes)):
        raise ValueError('Source code dimensions')
    def cell(row,col):
        ring=[vertices[row][col],vertices[row][col+1],vertices[row+1][col+1],vertices[row+1][col],vertices[row][col]]
        west,east=min(p[0] for p in ring),max(p[0] for p in ring)
        south,north=min(p[1] for p in ring),max(p[1] for p in ring)
        if west>=east or south>=north:raise ValueError('Degenerate footprint')
        value=values[row][col]
        valid=value is not None and value!=data['nodata'] and (mask is None or mask[row][col]==1)
        top=surface[row][col] if surface is not None else None
        top_valid=top is not None and top!=data.get('surfaceNodata',data['nodata'])
        x=transform['x0']+col*resolution;y=transform['y0']-row*resolution
        return dict(row=row,col=col,elevationM=value if valid else None,mask='valid' if valid else 'void',surfaceElevationM=top if top_valid else None,surfaceMask='valid' if top_valid else 'void',sourceCode=codes[row][col] if codes is not None else None,bounds=[west,south,east,north],nativeBounds=[x,y-resolution,x+resolution,y],geometry={'type':'Polygon','coordinates':[ring]})
    points=[p for row in vertices for p in row]
    coverage=[min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)]
    def sample(point):
        w,s,e,n=coverage
        if w<=point[0]<=e and s<=point[1]<=n:
            # Approximate inverse is only an index accelerator; exact retained
            # quadrilaterals determine membership. Fallback retains correctness.
            a=vertices[0][0];u=[vertices[0][-1][i]-a[i] for i in (0,1)];v=[vertices[-1][0][i]-a[i] for i in (0,1)]
            det=u[0]*v[1]-u[1]*v[0]
            if abs(det)<1e-18:raise ValueError('Degenerate geographic grid')
            x,y=point[0]-a[0],point[1]-a[1]
            col=math.floor((x*v[1]-y*v[0])/det*width);row=math.floor((u[0]*y-u[1]*x)/det*height)
            candidates=[(r,c) for r in range(max(0,row-2),min(height,row+3)) for c in range(max(0,col-2),min(width,col+3))]
            for r,c in candidates:
                candidate=cell(r,c)
                if inside_ring(point,candidate['geometry']['coordinates'][0]):return candidate
            for r in range(height):
                for c in range(width):
                    candidate=cell(r,c)
                    if inside_ring(point,candidate['geometry']['coordinates'][0]):return candidate
        return dict(row=None,col=None,elevationM=None,mask='outside',surfaceElevationM=None,surfaceMask='outside',sourceCode=None,bounds=None,nativeBounds=None,geometry=None)
    return data,sample,coverage


def view(site,bearing=0,product="mrdem"):
    if product not in ("mrdem","hrdem"):raise ValueError("Unknown terrain product")
    resolution=30 if product=="mrdem" else 1
    origin,bearing=selection(site,bearing)
    record=read(product+'-470',site)
    data,sample,coverage=decode(record['payload'],site,resolution)
    ray=[dict(sample(destination(origin,bearing,d)),distanceM=d) for d in range(0,1001,50)]
    return dict(site=site,origin=origin,bearing=bearing,source=data['source'],edition=data['edition'],receipt=record['receipt'],derivedReceipt=record.get('derivedReceipt'),expires=record['expires'],digest=record['digest'],attribution=data['attribution'],resolutionMetres=resolution,crs=data['crs'],datum=data['datum'],units='m',coverage=coverage,center=sample(origin),ray=ray,maskSource='provider' if data['mask'] is not None else 'derived from retained nodata',sourceRequests=0,limitations=f'Native {resolution} m terrain and surface cells; no interpolation. Geographic bounds are envelopes of transformed native corners. Ray samples every 50 m to 1 km; outside and void cells remain unknown. Static edition is not forecast validity. DTM and DSM are shown separately with no height inference. No comparison to incompatible vertical datums, building-height addition or clearance claim.')
