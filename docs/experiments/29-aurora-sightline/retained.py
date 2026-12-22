"""Offline provider-coordinate trace and separately labelled timing fixtures."""
import json
import importlib.util
import socket
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch
from proof import project, clearance, outcome
from m4.aurora import evidence, Reader
from m4.cache import CAMPAIGN_CACHE


def helper(folder, file):
    path=Path(__file__).parent.parent/folder/file
    spec=importlib.util.spec_from_file_location(folder.replace('-','_'),path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    timing=helper('28-aurora-lead','proof.py')
    terrain=helper('21-horizon-mask','coarse.py')
    target='2026-12-22T16:25:00Z'
    cutoff='2026-12-22T15:10:00Z'
    profiles=json.loads((Path(__file__).parent.parent/'21-horizon-mask/coarse-profiles.json').read_text())
    with patch.object(socket.socket,'connect',side_effect=AssertionError('network forbidden')):
        cache=Reader(CAMPAIGN_CACHE)
        a=evidence(cache,target,cutoff,cutoff,'visual')
        b=evidence(cache,target,cutoff,cutoff,'camera')
        row=a['rows'][0]
        assert row['status']=='supporting evidence' and row['anchors']==b['rows'][0]['anchors']
        assert len(row['anchors'])==2 and len(row['digest'])==64
        assert row['originalReceipt'] and row['observationUtc'] and row['valid']==target
        for anchor,name in zip(row['anchors'],('stjohns','whitbourne')):
            profile=profiles[name]
            lat,lon=profile['latitude'],profile['longitude']
            assert profile['received_utc'] and profile['sha256']
            for height in (110,250):
                az,el=project(anchor['latitude'],anchor['longitude']-360,height,observer=(lat,lon))
                assert az is None or 0<=az<360
                assert -90<=el<=90
                compared=terrain.compare(profile,dict(site=name,azimuth_deg=az,elevation_deg=el,
                    convention='deg;true-north-clockwise;topocentric;AIRLESS;UTC'))
                assert compared['actual_clearance']=='unknown'
                print(name, height, json.dumps({k:compared[k] for k in ('azimuth_deg','elevation_deg','bracket_left_deg','bracket_right_deg','left_horizon_deg','right_horizon_deg','interpolated_terrain_deg','actual_clearance')}))
                # Local obstruction uncertainty is not supplied by the coarse DEM.
                assert clearance(el,None) in ('unknown','blocked')
                assert outcome(geometry='unknown',cloud='unknown',background='unknown',coverage=None)[1]=='unknown'
            assert anchor['nativeIntensity']==0
            assert profile['response']['outputs']
        assert 'Malformed' not in row['reason']
        assert evidence(cache,target,'2026-12-22T17:20:00Z',cutoff,'visual')['rows'][0]['status']=='unavailable'
        assert evidence(None,target,cutoff,cutoff,'visual')['rows'][0]['status']=='unavailable'
        # Explicit fixture times, independent of the actual record's forecast lead.
        decision=datetime.fromisoformat(cutoff.replace('Z','+00:00'))
        fixture_target=decision+timedelta(minutes=60)
        fictional=dict(observed=cutoff,issued=cutoff,received=cutoff,quality='good',mode='solar_wind',target=fixture_target.isoformat())
        short=timing.evaluate(fictional,decision,20,10)
        long=timing.evaluate(fictional,decision,120,10)
        assert short['status']=='usable' and short['ready_minutes']==30
        assert long['status']=='expired' and long['ready_minutes']==-70
        assert timing.evaluate(dict(fictional,received=None),decision,20,10)['status']=='unknown'
        actual=dict(observed=row['observationUtc'],issued=row['release'],received=row['originalReceipt'],target=target,mode='unknown',quality=None)
        assert timing.evaluate(actual,decision,20,10)['status']=='unknown'
        print('Fixture readiness',json.dumps(dict(short=short,long=long)))
        assert decision+timedelta(minutes=30)<fixture_target<decision+timedelta(minutes=130)
        assert clearance(project(55,-53,110)[1],(8,10))=='blocked'
        assert clearance(project(48,-53,110)[1],(8,10))=='eligible'
        local=datetime.fromisoformat(target.replace('Z','+00:00')).astimezone(ZoneInfo('America/St_Johns'))
        assert local.strftime('%H:%M')=='12:55'
        again=evidence(cache,target,cutoff,cutoff,'visual')
        assert again==a
    print('PASS retained two-site coordinates, metadata, assumed heights, coarse-profile provenance, unknown visibility, expired and missing evidence, repeat read')
    print('PASS separate 30/130-minute readiness fixture against 60-minute target and ridge/overhead geometry')

if __name__=='__main__': main()
