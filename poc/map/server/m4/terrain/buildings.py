"""Retained Overture footprints and horizontal ray contact only."""
import json
import math
from .geometry import selection, destination, polygons, ray_distance
from .retained import read


def view(site,bearing=0):
    origin,bearing=selection(site,bearing)
    record=read('overture-470',site)
    data=json.loads(record['payload'])
    if data.get('schemaVersion')!=1 or data.get('site')!=site or data['buildings']['type']!='FeatureCollection':raise ValueError('Building metadata')
    coverage=data['coverage']
    if len(coverage)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in coverage) or not coverage[0]<=origin[0]<=coverage[2] or not coverage[1]<=origin[1]<=coverage[3]:raise ValueError('Building coverage')
    source_features=data['buildings']['features']
    if len(source_features)>10000:raise ValueError('Too many retained buildings')
    features=[];ids=set();vertex_count=0
    for feature in source_features:
        if feature['type']!='Feature':raise ValueError('Invalid feature')
        geometry=feature['geometry'];parts=polygons(geometry)
        points=[p for part in parts for ring in part for p in ring]
        vertex_count+=len(points)
        if vertex_count>250000:raise ValueError('Too many vertices')
        if max(p[0] for p in points)<coverage[0] or min(p[0] for p in points)>coverage[2] or max(p[1] for p in points)<coverage[1] or min(p[1] for p in points)>coverage[3]:raise ValueError('Footprint outside retained crop')
        props=feature['properties'];identifier=str(props.get('id',feature.get('id','')))
        if not identifier or len(identifier)>256 or identifier in ids:raise ValueError('Missing or duplicate building ID')
        ids.add(identifier)
        height=props.get('height')
        status='missing' if height is None else 'known'
        if height is not None and (isinstance(height,bool) or not isinstance(height,(int,float)) or not math.isfinite(height) or height<0):height=None;status='invalid'
        contact=ray_distance(origin,bearing,geometry)
        height_source=props.get('heightSource')
        if not isinstance(height_source,str):height_source=None
        features.append(dict(type='Feature',id=identifier,geometry=geometry,properties=dict(id=identifier,heightM=height,heightStatus=status,heightSource=height_source,geometrySource=props.get('geometrySource') if isinstance(props.get('geometrySource'),str) else None,hasParts=props.get('hasParts') if isinstance(props.get('hasParts'),bool) else None,isUnderground=props.get('isUnderground') if isinstance(props.get('isUnderground'),bool) else None,intersectsRay=contact is not None,intersectionDistanceM=contact)))
    return dict(site=site,origin=origin,bearing=bearing,source=data['source'],release=data['release'],receipt=record['receipt'],derivedReceipt=record.get('derivedReceipt'),expires=record['expires'],digest=record['digest'],attribution=data['attribution'],coverage=coverage,buildings=dict(type='FeatureCollection',features=features),ray=dict(type='LineString',coordinates=[destination(origin,bearing,d) for d in range(0,1001,50)]),sourceRequests=0,limitations='Overture PMTiles zoom 14, extent 4096: quantized vector footprints, duplicate buffered geometries unioned by provider ID, building layer only; building parts excluded and edge clipping possible. Microsoft ML Buildings heights are estimates. Retained provider footprints in bounded crop; absence is not evidence of no buildings. Heights are provider metres when present, not datum-compatible absolute roof elevations. Missing/invalid heights remain unknown. Contacts are horizontal geometry only along a sampled 1 km true-bearing ray, not an optical obstruction or clearance result. Trees, current changes and access remain unknown.')
