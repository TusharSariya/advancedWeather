# Pinned cloud inputs for regional paths

[#777](https://github.com/TusharSariya/advancedWeather/issues/777) reads the four native cloud fields from the private [#761 expanded index](../../../wn3-trajectories/expanded/README.md) for [#741's regional sampler](../paths/README.md). [#749](https://github.com/TusharSariya/advancedWeather/issues/749) can use the adapter to replay the same member and replicate at both sites.

## Support and availability

The retained inputs are WeatherNext 3 low, medium, high and total cloud fractions (unit `1`) with the same run, member, hourly valid instant and selected native 0.1° grid centre. The two nearest grid centres represent St. John's and Whitbourne, separated by nine longitude increments and two latitude increments. The index retains leads 1–360 in its extended revision and leads 1–240 in the older pin. A lead is an hourly validity instant. The cache does not establish within-hour cloud timing, independent area measurements or a provider-defined footprint shared by the physical layers. The field names and units are recorded in the [native formats notes](../../../source-wn3/cloud-storage/formats.md).

For one sensitivity experiment, the adapter treats each centre as representing a nominal 0.1° × 0.1° cell. It lays out the cells in a shared equirectangular plane at the first centre's latitude, with about 11.1 km per north–south step and latitude-scaled east–west steps. The sampler receives disjoint rectangular footprints with half-open edges and no support in the gap between them. This footprint, common layer support and the total-as-union interpretation are explicit modeling assumptions. The default withholds the joint law.

The adapter checks exact run, revision, cell order and native centres, UTC hour alignment, dimensionless units and consistency of masks. The expanded index enforces rights, retention and each band's actual availability by the cutoff. A later band becomes available only when its recorded receipt reaches the cutoff. Release and readiness remain separate from receipt. The adapter never borrows from a newer revision or a summary series.

The [#740 exact-union criterion](../overlap/README.md) is applied to the decoded values as reported, even when the assumption is disabled, so the diagnostics identify the incompatible inputs. The index decodes native float32 fractions on the 0–1 scale. The adapter and sampler use their reported decimal values for exact arithmetic, with no percent conversion, tolerance, clipping or rounding interval model. The native numerical precision does not establish a measurement interval. A complete frame outside the union bounds is `impossible` **under that interpretation**. An incomplete frame is `missing` and retains its per-layer gap reasons. A compatible frame is `unsupported` by default and becomes `eligible` only with the explicit assumption. The sampler returns an unknown mask for all three unavailable cases and for interpolation that requires either unavailable endpoint. Provider fractions remain available in the pinned member frames. Synthesized masks and cloud-only outcomes are conditional simulation results.

## Private replay on 2026-12-23 UTC

Counts are per member, lead and town, with all 64 members weighted equally. This replay used the read-only local index and cost $0.

| Pinned window with the union assumption | Eligible | Impossible | Missing |
| --- | ---: | ---: | ---: |
| Extended pin, leads 1–360 | 20,384 | 25,696 | 0 |
| Extended pin, leads 24–25 | 26 | 230 | 0 |
| Extended pin, leads 24–25 at lead 24's band receipt | 17 | 111 | 128 |
| Older pin, leads 240–241 | 61 | 67 | 128 |
| Extended pin, leads 240–241 | 115 | 141 | 0 |

The default classified 20,384 of the 46,080 full-window frames as unsupported and supplied zero eligible frames. With the assumption enabled, all 128 missing frames at the early cutoff were lead 25 and all 128 missing frames in the old pin were lead 241. The complete extended pin had 184,320 present layer values. There were zero out-of-domain frames. Among incompatible frames, 17,668 totals were below the largest layer fraction and 8,028 exceeded the layer sum. These counts measure disagreement with the exact-union hypothesis for this retained run.

Four reproducible stationary replicates per member exercised both towns at leads 24–25. No member had both towns available at both hours under the assumption. Member 63 had one eligible frame, Whitbourne at lead 24, and three incompatible frames. All four of its replicates abstained at those three frames and kept their original combined mass of 1/64. Across the full window, 6,250 member-hours had eligible inputs for both towns, spanning 340 leads. There were 3,653 member-windows with both towns eligible at both adjacent hourly endpoints, spanning 317 windows. Leads 7–8 had the largest subset in this retrospective coverage scan, 42 of 64 members. Those valid times preceded the full pin’s receipt. For a decision at that receipt, lead 10 was the first strictly future validity. There were 3,408 paired member-windows across 308 strictly future adjacent-hour windows. Leads 17–18 had the largest future subset, 36 of 64 members. A comparison requiring both towns at both endpoints must keep the other 28 member masses as unresolved for that paired bracket. The synthetic tests exercise a fully available paired replay in which two points advect onto the same tile, a missing middle layer, an incorrect centre, wrong units, invalid cadence, expiry and pinned revision boundaries. This evidence establishes input coverage and conditional behavior for the stated experiment. Forecast calibration, cloud persistence and trip outcomes remain unmeasured.

## Offline rerun and callable interface

Use the installed server environment with NumPy. From the repository root, set `PYTHONPATH` and run the focused tests.

```sh
export PYTHONPATH="poc/map/server${PYTHONPATH:+:$PYTHONPATH}"
python -B -m unittest avalon.test_v4_cloud_inputs avalon.test_v4_paths avalon.test_v4_overlap -v
git diff --check
```

Call `read_cloud_inputs` with an explicit UTC run, revision, cutoff, both native cell IDs in the index's town order, an inclusive UTC hour range and member-to-mass mapping. Keep missing members at their original mass. `batch.paths(model, seed=..., replicates=...)` returns one set to use for every policy and site in the same replay. `batch.sites` supplies names and projected centres for mask queries. Use new batches for different decision cutoffs. Trip callers must also select an event window after the decision cutoff. The adapter deliberately accepts past validities for retrospective input diagnostics. A record available at the selected cutoff can still be outside the future event window. Keep the batch and its draws in memory for the private replay and discard them by the original expiry.

The command below selects the two already retained revisions by their horizons for this experiment, then passes the explicit pins to the adapter. It stops if either selection ceases to be unique or eligible. It prints counts only.

```sh
python -B - <<'PY'
from collections import Counter
from datetime import datetime, timedelta
from fractions import Fraction

from avalon.v4_cloud_inputs import read_cloud_inputs
from avalon.v4_paths import PathModel
from m4.wn3.expanded import ExpandedIndex
from m4.wn3.trajectories import MEMBERS

with ExpandedIndex() as index:
    snapshots = index.snapshots()
    short, = [s for s in snapshots if len(s["available_leads"]) == 240]
    full, = [s for s in snapshots if len(s["available_leads"]) == 360]
    weights = dict.fromkeys(MEMBERS, Fraction(1, 64))

    def read(snapshot, first, last, *, cutoff=None, masses=weights, assume=True):
        run = datetime.fromisoformat(snapshot["run"])
        return read_cloud_inputs(
            index, run=snapshot["run"], revision=snapshot["revision"],
            cutoff=cutoff or snapshot["receipt"],
            cell_ids=[cell["id"] for cell in snapshot["cells"]],
            start=(run + timedelta(hours=first)).isoformat(),
            end=(run + timedelta(hours=last)).isoformat(),
            member_masses=masses, assume_cell_union=assume,
        )

    first_receipt = read(full, 24, 24).receipt
    assert first_receipt is not None
    expanded = read(full, 1, 360)
    print("Full pin", expanded.counts())
    split = dict.fromkeys(("invalid domain", "below largest layer", "above layer sum"), 0)
    paired_hours, paired_windows = Counter(), Counter()
    for member in expanded.members:
        previous = False
        for lead, frames in enumerate(zip(*(f.frames for f in member.footprints), strict=True), 1):
            paired = all(frame.common_union for frame in frames)
            if paired:
                paired_hours[lead] += 1
                if previous:
                    paired_windows[lead - 1] += 1
            previous = paired
            for frame in frames:
                if None in frame.fractions:
                    continue
                *layers, total = map(lambda value: Fraction(str(value)), frame.fractions)
                if any(not 0 <= value <= 1 for value in (*layers, total)):
                    split["invalid domain"] += 1
                elif total < max(layers):
                    split["below largest layer"] += 1
                elif total > sum(layers):
                    split["above layer sum"] += 1
    print("Exact compatibility", split)
    print("Paired member-hours and distinct leads", sum(paired_hours.values()), len(paired_hours))
    print("Paired member-windows and distinct windows", sum(paired_windows.values()), len(paired_windows))
    print("Best retrospective window by first lead and member count", paired_windows.most_common(1))
    first_future = (
        datetime.fromisoformat(full["receipt"]) - datetime.fromisoformat(full["run"])
    ) // timedelta(hours=1) + 1
    future_windows = Counter({
        lead: count for lead, count in paired_windows.items() if lead >= first_future
    })
    print("First strictly future lead", first_future)
    print("Future paired member-windows and distinct windows",
          sum(future_windows.values()), len(future_windows))
    print("Best future window by first lead and member count", future_windows.most_common(1))
    print("Default interpretation", read(full, 1, 360, assume=False).counts())
    print("Early cutoff", read(full, 24, 25, cutoff=first_receipt).counts())
    print("Older boundary", read(short, 240, 241).counts())
    print("Extended boundary", read(full, 240, 241).counts())

    def paired_signatures(batch):
        return tuple(
            tuple(draw.mask_at(site.name, frame.valid, site.center_km)
                  for frame in batch.frames if frame.member == draw.parent.member
                  for site in batch.sites if site.name == frame.site)
            for draw in batch.paths(PathModel("stationary"), seed=777, replicates=4)
        )

    boundary = read(full, 24, 25)
    first = paired_signatures(boundary)
    assert first == paired_signatures(read(full, 24, 25))
    assert len(first) == 256 and all(len(draw) == 4 for draw in first)
    print("Two-town boundary", boundary.counts())
    print("Fully available paired draws", sum(None not in draw for draw in first))
    last_member = read(full, 24, 25, masses={63: weights[63]})
    print("Member 63 boundary", last_member.counts())
PY
```
