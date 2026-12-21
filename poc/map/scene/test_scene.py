import copy
import json
import tempfile
import unittest
from pathlib import Path
import generate as g


class SceneTests(unittest.TestCase):
    def test_repeat(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            g.generate(a); g.generate(b)
            for i in range(19):
                self.assertEqual((Path(a)/f'{i}.bin').read_bytes(),(Path(b)/f'{i}.bin').read_bytes())
            g.validate(g.manifest(),a)
            self.assertEqual(sum((Path(a)/f'{i}.bin').stat().st_size for i in range(19)),2490368)

    def test_references(self):
        refs = json.loads(Path(__file__).with_name('references.json').read_text())
        for p in refs['probes']:
            self.assertEqual(list(g.cell(*p['lon_lat'])),p['cell'])
        for p in refs['samples']:
            body=g.frame(p['frame']); c,r=p['cell']; offset=r*256+c
            self.assertEqual([body[offset],body[65536+offset]],p['values'])
        for point in [[-52,48],[-55,46.25],[-61,48],[-55,52]]:
            with self.assertRaises(ValueError): g.cell(*point)
        self.assertEqual(g.cell(-60.5,51.85),(0,0))
        self.assertNotEqual(g.frame(6)[198*256+234],g.frame(7)[198*256+234])

    def test_clock_urls(self):
        m=g.manifest()
        for i, f in enumerate(m['frames']):
            self.assertEqual(f['url'],f'/api/v1/scenes/newfoundland-evening-v1/frames/{i}')
        for i,t in [(6,'01:30'),(14,'03:30'),(18,'04:30')]:
            self.assertEqual(m['frames'][i]['valid_utc'],f'2027-01-10T{t}:00Z')

    def test_rejections(self):
        with tempfile.TemporaryDirectory() as d:
            g.generate(d)
            mutations=[lambda m:m['frames'][0].update(index=0.0),
                       lambda m:m['frames'][0].update(index=False),
                       lambda m:m['frames'].pop(),
                       lambda m:m['frames'].append(m['frames'][0]),
                       lambda m:m['frames'][6].update(valid_utc=g.stamp(7)),
                       lambda m:m['grid'].update(bounds=list(reversed(g.BOUNDS))),
                       lambda m:m['frames'][0].update(url='/wrong')]
            for mutate in mutations:
                m=copy.deepcopy(g.manifest()); mutate(m)
                with self.assertRaises(ValueError):g.validate(m,d)
            for offset,value in [(0,101),(65536,2)]:
                body=bytearray(g.frame(0)); body[offset]=value
                (Path(d)/'0.bin').write_bytes(body)
                with self.assertRaisesRegex(ValueError,'invalid .* value'):g.validate(g.manifest(),d)

if __name__ == '__main__':unittest.main()
