"""Offline synthetic adapter boundaries; real retained records checked separately."""
import json
import unittest
from unittest.mock import patch, Mock
from m4.terrain.retained import read
from m4.terrain.mrdem import view as relief
from m4.terrain.buildings import view as buildings
from m4.terrain.geometry import SITES


def record(value):
    return dict(payload=json.dumps(value).encode(),receipt='2026-12-22T00:00:00+00:00',expires=9999999999,digest='synthetic')


def relief_fixture():
    lon,lat=SITES['st-johns']
    return dict(schemaVersion=1,site='st-johns',source='Synthetic boundary test',edition='synthetic',crs='EPSG:3979',datum='CGVD2013',resolutionMetres=30,units='m',width=1,height=1,transform=dict(x0=1,dx=30,rx=0,y0=31,ry=0,dy=-30),values=[[12.25]],mask=[[1]],nodata=-9999,wgs84Vertices=[[[lon-.0002,lat+.0002],[lon+.0002,lat+.0002]],[[lon-.0002,lat-.0002],[lon+.0002,lat-.0002]]],attribution='Synthetic')


def building_fixture():
    lon,lat=SITES['st-johns']
    ring=[[lon-.001,lat-.001],[lon+.001,lat-.001],[lon+.001,lat+.001],[lon-.001,lat+.001],[lon-.001,lat-.001]]
    return dict(schemaVersion=1,site='st-johns',source='Synthetic',release='Synthetic',coverage=[lon-.01,lat-.01,lon+.01,lat+.01],attribution='Synthetic',buildings=dict(type='FeatureCollection',features=[dict(type='Feature',geometry=dict(type='Polygon',coordinates=[ring]),properties=dict(id='synthetic',height=None))]))


class AdapterChecks(unittest.TestCase):
    def test_relief_void_and_outside(self):
        data=relief_fixture()
        with patch('m4.terrain.mrdem.read',return_value=record(data)):
            result=relief('st-johns',360)
            self.assertEqual(result['center']['elevationM'],12.25)
            self.assertEqual(result['bearing'],0)
            self.assertEqual(result['ray'][-1]['mask'],'outside')
            self.assertIsNone(result['ray'][-1]['elevationM'])
        for value,mask in [(None,1),(-9999,1),(12.25,0)]:
            data['values']=[[value]];data['mask']=[[mask]]
            with patch('m4.terrain.mrdem.read',return_value=record(data)):
                self.assertEqual(relief('st-johns')['center']['mask'],'void')
                self.assertIsNone(relief('st-johns')['center']['elevationM'])
        data['width']=2
        with patch('m4.terrain.mrdem.read',return_value=record(data)):
            with self.assertRaises(ValueError):relief('st-johns')

    def test_height_presence_and_contacts(self):
        data=building_fixture()
        for value,status in [(None,'missing'),(0,'known'),(7.5,'known'),(-1,'invalid'),('7','invalid')]:
            data['buildings']['features'][0]['properties']['height']=value
            with patch('m4.terrain.buildings.read',return_value=record(data)):
                feature=buildings('st-johns')['buildings']['features'][0]['properties']
                self.assertEqual(feature['heightStatus'],status)
                self.assertEqual(feature['intersectsRay'],True)
                self.assertEqual(feature['intersectionDistanceM'],0)
                self.assertEqual(feature['heightM'],value if status=='known' else None)
        data['site']='whitbourne'
        with patch('m4.terrain.buildings.read',return_value=record(data)):
            with self.assertRaises(ValueError):buildings('st-johns')


class ParentChecks(unittest.TestCase):
    def test_parent_digest_expiry_receipt(self):
        key=dict(source='synthetic',initialization='2026-12-22T00:00:00+00:00',valid='2026-12-22T00:00:00+00:00',revision='synthetic',member='native',field='st-johns',level='native',geometry='grid',region='avalon')
        raw=dict(digest='parent',receipt='2026-12-22T01:00:00+00:00',expires=100)
        data=dict(parents=[dict(key=key,digest='parent')],receipt=raw['receipt'])
        derived=dict(record(data),expires=200)
        for parent,raises in [(raw,False),(None,True),(dict(raw,digest='changed'),True)]:
            reader=Mock();reader.catalogue.return_value=[dict(key=key)];reader.get.side_effect=[dict(derived),parent]
            with patch('m4.terrain.retained.Reader',return_value=reader):
                if raises:
                    with self.assertRaises(ValueError):read('synthetic','st-johns')
                else:
                    result=read('synthetic','st-johns')
                    self.assertEqual(result['expires'],100)
                    self.assertEqual(result['receipt'],raw['receipt'])
                    self.assertEqual(result['derivedReceipt'],derived['receipt'])
        data['receipt']='2026-12-21T00:00:00+00:00'
        reader=Mock();reader.catalogue.return_value=[dict(key=key)];reader.get.side_effect=[record(data),raw]
        with patch('m4.terrain.retained.Reader',return_value=reader):
            with self.assertRaises(ValueError):read('synthetic','st-johns')


if __name__=='__main__':unittest.main()
