# Traffic comparison UI

Issue #548, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, Google Routes traffic-aware estimates, Open source view. Choose the illustrative direction and departure in UTC or copy the forecast hour. The inspector displays the requested local time and matching requirements. Google traffic duration, Google static duration and the OSRM baseline remain separately unavailable.

The [retained source review](../../../source-google-routes/README.md) contains synthetic reader examples only. No eligible estimate or numerical UI contract is retained. Access, billing bounds, display attribution and retention rights require verification before any provider use. No paid request, credentials, storage or provider traffic is introduced.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard activation, invalid departure, direction change, forecast-time copy, disabled estimate, cleanup, overflow and zero external requests. Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-51/check.mjs with the local launcher on port 49548. BASE_URL may target another local server.

Keep #548 open for a permitted real estimate, matching baseline, expiry and retention validation. Hand off shared Trip navigation to #474 and combined release checks to #475.
