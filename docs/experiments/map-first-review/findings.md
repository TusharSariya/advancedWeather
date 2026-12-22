# Browser review of the map-first design

## What to change first

Open the map with the selected forecast extent, both towns and one shared clock visible. Put a persistent key on the map that says which variable supplies the shading. Show a separate, named status for each selected overlay, including gaps. An observer looking for wind should never have to guess whether the remaining colours show wind or clouds.

Give the sidebar one job at a time. The layer picker chooses the variable, model and display. A place inspector shows readings. The source catalogue explains provenance. On a phone, keep the map and time visible above a collapsible sheet. Move lengthy quality checks and technical identifiers into expandable details.

## Evidence and proposed acceptance

The baseline was commit `af263b0463b9984b3439d235f6bf44a699c5e48a`. Each registered panel was reviewed separately. Seven additional workflows exercised the design across features. Chrome ran on desktop and emulated phone viewports, including keyboard and touch interactions. These are interface reviews. They do not demonstrate production readiness, validate all provider records or substitute for field observations.

### 1. Open at the answer

Each of the 51 public catalogue routes was opened at 1366, 390 and 320 pixels. We measured where the first feature heading landed 350 ms after activation. The sticky selector obscured part or all of that heading, or the heading was already above it, in 145 of 153 openings. Focus landed on the document body in all 153. These counts include repeated routes at different widths.

| Width | Headings above the usable area | Fully visible after the trial |
|---|---:|---:|
| 1366 px | 46 of 51 | 51 of 51 |
| 390 px | 49 of 51 | 51 of 51 |
| 320 px | 50 of 51 | 51 of 51 |

A temporary browser trial focused the new heading, reset panel scroll, then aligned the heading below the sticky selector. The entire heading became visible in all 153 cases. Implement that behaviour in the shared navigation. On Back, restore the catalogue query, opener and scroll position. Test an empty search as well as a successful one.

A second check found nonempty accessible names on all 224 visible input, select and textarea instances in the initial feature content at 390 px. The persistent clock, buttons and later-revealed controls were outside that count. Preserve the existing names. This check does not establish screen-reader usability.

### 2. Identify every visible layer

At a missing wind hour the retained table cleared but the cloud raster stayed visible on all three screens. On a phone, the explanation was below the initial viewport. Put the gap next to the persistent layer key. Never draw zero precipitation for missing data. Prefer one shaded field, wind arrows where paired components exist, and labels with units for sparse samples. If overlays compete, let the user inspect additional values by place.

A four-layer trial at one hour in the portable prototype tested three arrangements. The numbers below count wind arrows drawn by the canvas. They measure available space, not forecast quality.

| Width | Current legend | Legend below map | Below map, arrows placed before numeric labels |
|---|---:|---:|---:|
| 320 px | 2 | 5 | 10 |
| 390 px | 3 | 7 | 12 |

Try the third arrangement on phones. It preserves a useful direction pattern and costs vertical space below the map. Keep the detailed key collapsible and keep town names readable. The trial did not modify the shipped explorer or the saved prototype.

### 3. Keep one source per variable and one shared time

Cloud levels belong in a single field control. The chosen default applies unless a layer has an explicit override. Keep the override visible through time and model changes. Use the ensemble mean as the initial summary and separate it from a selected member. Make the supported hours visible before selecting a member. Do not silently substitute another source or simulation.

A targeted local replay check covered 96 town readings across three viewport sizes. It compared cloud to its displayed precision and checked member and mean values against the native panel and local API. Additional checks compared 24 temperature, dew point, humidity and speed readings at one common hour. Moving from Map to Compare to Trip and back preserved the selected place, model and hour in the prototype. These counts include repeated checks at different widths. They do not cover all timestamps, products, pixels or missingness conditions.

### 4. Give each feature a suitable view

- **Map** shows spatial fields, satellite footprints, observation points, survey boundaries, land classes and building outlines. A dated sample stays confined to its coverage. Identify any background that remains visible.
- **Place inspector** pairs bearings with profiles or distance bars. Keep angle, height source, unknown sectors and units nearby. A building outline alone cannot establish clearance.
- **Sky** pairs dated target positions with a dome or altitude chart. Aurora drivers need aligned traces. Event contacts, annual imagery and archive records retain their own clocks.
- **Compare** uses the same hours as columns for each place. Offer it as soon as two places are selected. Preserve missing values and the active source.
- **Trip** aligns departure, setup, observing and return windows. Put restrictions, access, ferries and evidence gaps beside the journey leg they affect.
- **Data and examples** keep source inspection, opt-in records, demonstration scenes and retained forecasts distinguishable. Keep protected records out of the public catalogue navigation.

### 5. Keep example navigation explicit

The trip walkthrough’s Return to map opened the simulated site chooser at all three sizes. A user who enters a demonstration from a retained forecast should have an explicit way to restore that same source, hour, place and viewport. The evidence guide should be available without changing the map scene.

The three protected routes withheld public actions. The isolated fictional demonstrations cleared the current details on withdrawal. In the paired example, reopening the demonstration brought back the fictional content without a new consent step. If the action clears only this view, describe that behaviour explicitly. Before any real-record use, define and test durable withdrawal separately.

## Scope limits

Screenshots, local values, private reports and data stores are excluded. Tests used local playback, labelled demonstrations and explicit unavailable states. Protected workflows used isolated fictional records only. No external basemap requests or provider refreshes were part of this study. The results do not establish physical-device behaviour, complete numerical parity, live geography, access permission or measured forecast skill. Unavailable products still require the relevant input before a populated view can be accepted.

The application and saved prototype are unchanged by this findings package. [All 99 recommendations](decisions.md) retain the registered feature names and shared-workflow scope. The three-width coverage does not mean every interaction passed at every size.
