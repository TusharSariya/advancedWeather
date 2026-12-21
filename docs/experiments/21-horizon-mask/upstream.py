"""Offline upstream evidence demonstration, without claiming real horizon coverage."""
import csv
import json
from prototype import ROOT, mask, intersect


def main():
    source = ROOT.parent/'18-jupiter-track/tracks.csv'
    with source.open() as f:
        tracks = list(csv.DictReader(f))
    with (ROOT/'upstream-intersections.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(tracks[0])+['mask_kind','result'], lineterminator='\n')
        writer.writeheader()
        for row in tracks:
            assert 'AIRLESS' in row['convention']
            writer.writerow(row | {'mask_kind':'synthetic-only;not-site-terrain', 'result':intersect(mask(float(row['azimuth_deg'])),float(row['elevation_deg']))})
    evidence = json.loads((ROOT.parent/'20-elevation-coverage/observed.json').read_text())
    pairs = {}
    for sample in evidence['samples']:
        key = tuple(sample[k] for k in ('region','point','item'))
        pairs.setdefault(key,{})[sample['role']] = sample
    valid = unknown = 0
    for pair in pairs.values():
        ground, surface = pair['dtm'], pair['dsm']
        for key in ('crs','transform','window_transform'):
            assert ground[key] == surface[key]
        for r in range(11):
            for c in range(11):
                ok = ground['valid'][r][c] and surface['valid'][r][c]
                if ok:
                    assert ground['values'][r][c] is not None and surface['values'][r][c] is not None
                    valid += 1
                else: unknown += 1
    assert (valid,unknown)==(363,1452)
    print(f'{len(tracks)} upstream track intersections with synthetic mask; {valid} paired valid and {unknown} unresolved window positions')

if __name__=='__main__': main()
