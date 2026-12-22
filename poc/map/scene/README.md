# Synthetic scene v1 - issue #250

This is a deterministic software fixture, not provider coverage, measured forecast
skill, a probability, or evidence for the M1 clear interval. Cost: zero; no network
or dependencies beyond Python 3. Outputs contain no private locations.

The complete [example manifest](manifest.example.json) is frozen by the JSON
Schema 2020-12 [schema](manifest.schema.json). Its const constraint deliberately
locks this particular scene, including hashes and URLs. The Python verifier also
rejects type substitutions such as floating indices and boolean indices. Consumers
serve this manifest unchanged. Incompatible contracts require a new version.

Run from the repository root:

```sh
python3 -B poc/map/scene/generate.py poc/map/scene/output
python3 -B poc/map/scene/generate.py poc/map/scene/output --verify
python3 -B -m unittest discover -s poc/map/scene -v
git diff --check
```

`output/` is ignored. It contains manifest.json, 0.bin through 18.bin, and the
separate invalid-fog.bin (fog value 2). Only the numbered files are valid frames.
All 19 bodies are 131072 bytes, totaling 2490368 bytes. Each has 65536 cloud bytes
then 65536 fog bytes, with offset `row*256+column` in each plane. Unknown is 255
independently in either plane. Hashes cover raw bytes, not a transport envelope.

The fixed integer seed is 17. The generator combines a quadratic curved moving
cloud band with coarse deterministic integer edge noise. Fog is a separate moving
elliptical patch with noisy edges. These shapes are schematic, not atmospheric
simulations. Arithmetic uses Python integer floor division and modulo. Five fixed
northwest diagnostic pixels and two frame-6 site overrides take precedence.

Projection uses Web Mercator with no world wrap. Bounds are geographic outer
edges, not pixel centres. Project before flooring: west-to-east columns and
north-to-south rows, northwest zero. West/north included, east/south excluded.
Centres use fractions `(column+0.5)/256`, `(row+0.5)/256` along projected edges.
`coordinate` accepts fractional edge indices, so call with those half offsets.

[Reference samples](references.json) hold independent geographic probes, including
0.01 cell on either side of internal boundaries. Latitude probes were calculated
using inverse `atan(sinh(y))`, independently of the generator's exponential
inverse. Sites map to (234,198) and (209,204). Frame 6 values are (80,1) and (20,0);
frame 7 changes the St. John's cloud value. Samples include all four corners,
zero, cloud-only unknown at (2,0), fog-only unknown at (3,0), and both unknown at
(4,0), across every frame. The southeast frame-6 cloud sample is 7: quadratic band
distance 34 and integer noise 9 give `100-102+9`.

Validation report: expected and actual 19 identical frames across two independent
temporary generations; expected and actual total 2490368 bytes; four test groups
pass. Clock checks cover 01:30Z, 03:30Z, 04:30Z and all 19 canonical URLs. Negative
cases reject missing/duplicate indices, wrong times, reversed bounds, wrong URLs,
type swaps and invalid cloud/fog bytes. Bounds reject excluded and outside edges.
No CSV is present; relative links resolve locally. Scientific limits: all values
are synthetic; neither real provider ingestion nor forecast calibration is tested.
