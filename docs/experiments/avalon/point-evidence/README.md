# Avalon point evidence replay

Refs #707, part of #691. The inspector uses [bounded point lookup](lookup/README.md), [terrain](terrain/README.md), [satellite](satellite/README.md) and [lighting](lighting/README.md). The spatial selection and the observation and cutoff clocks stay in the browser. The adapters separately qualify static terrain, the requested GOES scan and dated upward-radiance context around the same pin.

## Component checks

Run from the repository root with an existing Node installation.

```sh
node --test poc/map/server/avalon/test_point_inspector.mjs
```

Three tests passed. The browser-side terrain projection agreed with local offline PROJ coordinates within 1 µm at three public points. This checks implementation agreement for the nominal WGS84-to-EPSG:3979 operation, with field position and datum accuracy unresolved. A simulated terrain pixel preserved separate 18 m and 20 m heights and cleared on crop exit. The committed retained GOES sample yielded 241.410 K at the St. John’s C13 apparent centre, unavailable at Whitbourne, and unavailable before C13 receipt. Simulated daily lighting returned the eligible source mean and no qualified snow pair. A delayed, superseded read stayed cleared, verified bytes expired at the stored expiry, and the tile loader received bounded tile IDs and abort signals.

Ground and surface height, apparent cloud pixels and upward radiance inform different parts of a decision. The replay leaves physical visibility, access, actual observer height, cloud parallax error and glare unresolved. M5.5 receives the raw support and explicit gaps with no trip recommendation or calibrated observing probability.
