# Dated target geometry

Refs #513. The source catalogue opens Dated sky geometry. The selected site's retained Jupiter point appears on an azimuth and altitude chart, with both sites' numerical samples and provenance below. Target and site selectors clear unsupported samples. Use forecast time copies the active provider hour without changing the forecast. Exact retained dates can be explored separately.

The geometric horizon is an angular reference. Terrain obstruction, Sun and Moon records, independent ephemeris validation and a continuous track remain unavailable. No interpolation or extrapolation is performed. Keep this issue open for those required inputs.

Build and Chrome checks at 320 and 1280 pixels verify catalogue navigation, retained point display, keyboard controls, unsupported Moon and reference-hour clearing, overflow and zero external requests.

Run the server on port 49513 with the retained local inputs, then run from the repository root.

```sh
npm run build --prefix poc/map/web
node poc/map/e2e/m4/ui/source-16/check.mjs
git diff --check
```

The browser check accepts BASE_URL. No acquisitions, private inputs, campaign writes or spending. Hand off the shared navigation and release checks to #474 and #475.
