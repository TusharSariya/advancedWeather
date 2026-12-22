# CAMS column aerosol UI

Issue #507, parent #455. Implemented 2026-12-22. Open Source catalogue, Inspect local catalogue, CAMS composition forecasts, Open source view. Choose aerosol component, requested wavelength and site. The current map forecast hour is labelled as a reference and CAMS validity remains unknown. Open optical conditions links to the existing optics panel.

The local CAMS contract has no qualified numerical sample or exposed numerical API. All layer controls remain disabled. No values, colours, masks or provider clocks are fabricated. The panel explains missing licence, model cycle, wavelength, column support and receipt evidence. Species selection describes the requested comparison and makes no availability claim. A positive cell rendering path requires the source work package to provide its qualified contract. Keep the real cell/colour acceptance check open.

`npm run build --prefix poc/map/web` passed. With the local launcher on port 49507, `node poc/map/e2e/m4/ui/source-10/check.mjs` passed in Chrome at 320 and 1280 pixels. Checks cover actual catalogue entry, species and wavelength changes, unknown wavelength gating, site selection, disabled layer, keyboard navigation, unmount cleanup and no horizontal overflow. External requests were blocked and counted zero. No CAMS requests occur, so there is no asynchronous CAMS result to race or retain after unmount. These checks exercise unavailable behavior, not real field validation.

Handoff to #474 for shared navigation and #475 for combined release verification. The requested Atmosphere map layer remains unavailable pending qualified source input. No provider collection, costs, backend changes or private inputs were introduced.

## Retained CAMS integration, 22 December 2026

The source catalogue now opens ten qualified CAMS column bands from the local
optics API. This supersedes the unavailable-only view above. Select a band,
inspect its wavelength, species and native cell, or change the selected town.
The map uses native 0.4-degree footprints and a blue/yellow/red optical-depth
key. The shared forecast clock selects the retained 00 and 03 UTC frames.
Other hours clear the layer and values.

Initialization, receipt, local valid time and retention expiry accompany each
frame. Missing rights, wavelength or whole-column support withholds the layer.
Masked cells stay absent. Surface concentration and telescope performance
remain unknown. The view makes local API reads only.

The production build, eight repository checks and Chrome at 320/1280 pixels
pass. The browser check uses retained cells, keyboard selection, both hours,
a missing hour, omitted rights and a delayed response after navigation.
External requests are blocked and none are attempted. No provider requests,
production writes or spending occurred. The original shared forecast survives.

Run the existing source-10 check with BASE_URL for the local loopback server.
Hand off combined source navigation to #474 and release evidence to #475.
