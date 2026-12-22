# Night display

`themes` registers Display → Night display through the extension API. Native select and checkbox controls change an in-memory preference; reopening preserves it, refreshing resets it. Panel listeners are released on close. Extension cleanup removes the attributes. No map paint, camera, data selection, provider requests or layout rules are changed.

| Mode | Text | Control border | Focus |
| --- | --- | --- | --- |
| Dark | 15.77:1 | 8.57:1 | 16.08:1 |
| Red light | 11.41:1 | 7.99:1 | 13.26:1 |

These are computed sRGB contrast ratios against each opaque theme surface, not observations of screen luminance or dark adaptation. The overrides cover shell, legend text, buttons, native form controls, dialog surfaces within the app, focus and error text. Semantic evidence labels and border patterns remain; dimmed map colours must not be used alone to interpret weather. The map canvas uses a CSS display filter, never a paint-property rewrite, including when the renderer is unavailable. The labelled dark schematic fallback hides the canvas while retaining existing site markers, numeric readings and footer attribution. It is manually selected for styles that cannot be safely interpreted when dimmed; it does not claim geographic detail or weather coverage.

Run from repository root:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
(cd poc/map/web && npx playwright test --config src/extensions/themes/playwright.config.ts)
git diff --check
```

Actual results: build passed (existing large bundle warning); four Chrome tests passed. Offline local style double, external networking blocked, 320/375/1280 CSS-pixel viewports, reduced motion requested. Both theme changes preserve camera and readout; fallback hides imagery; simulated renderer failure remains unavailable while changing theme, attribution remains visible; closing/reopening retains the chosen mode. Contrast checks pass normal-text 4.5:1 and control/focus 3:1 thresholds. No CSV or relative documentation links added.

Limits: the scene API was unavailable during this run, so readings exercised the unavailable state. Mid-playback invariance with loaded cloud/fog frames remains unverified. Unsupported external style safety is handled by the manual schematic option, not automatic style detection; external provider styles were not fetched or verified. Native operating-system popups, monitor brightness and colour calibration cannot be guaranteed by page CSS. No field observations or forecast-skill evidence are supplied.

## Loaded playback reproduction and independent evidence

For loaded-frame checks, generate the local fixture and run the local server using the setup in `poc/map/server/README.md`, build the web app, then open `http://127.0.0.1:8000/?offline=1` with external network requests blocked. Open Display → Night display. Start Play at frame 6. Capture the current numeric readings and both `.site-marker` transform values immediately before and after selecting Dark within the same frame. Repeat with Red light at frame 7. Confirm playback subsequently advances and the camera remains unchanged. Frame advancement should change readings normally; compare within each frame, not across frame boundaries.

Independent orchestrator review reported production Chrome with the local scene API: Dark switch at frame 6 and Red switch at frame 7 preserved readings and both marker transforms, and playback advanced to frame 9. This is independent local simulated-scene evidence, not this worker's initial unavailable-API test or a field observation.

The follow-up regression test injects clearly synthetic loaded readout and popup markup, checking computed red text colours on town names, headings, timestamp and markers, plus marker/popup surfaces and popup arrow. It covers the previously missed `strong` and `div` text. Theme colour overrides now include dynamically rendered descendants, while preserving evidence text and border patterns. Actual follow-up result: five Chrome tests and the production build passed.
