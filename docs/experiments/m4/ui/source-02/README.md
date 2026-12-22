# WeatherNext run readiness

Refs #499. Open WeatherNext dissemination from the source catalogue. The picker reads the retained native member API and shows initialization, receipt, sentinel creation, revision, readiness, expiry and retained hours in UTC and local time. Provider release remains unknown.

The requested window must fit December 23 01–03 UTC and contain 64 ordered members. The decision cutoff excludes later receipts and survives panel navigation. Editing inputs clears eligibility. Opening the member map preserves the forecast hour and site. Outside native coverage the map shows unavailable.

One real run is retained. Complete-versus-newer-partial selection uses an isolated regression fixture. No second real run was acquired. The endpoint exposes a bounded current run and does not enumerate an archive or alter saved trips.

Production build and eight repository tests pass. Chrome at 320/1280 checks real readiness, keyboard member-map navigation, late cutoff, partial window and unavailable response. External traffic is blocked. The eligibility regression checks newer partial runs, unknown readiness and late receipt.

Reproduce with npm run build --prefix poc/map/web, node --experimental-strip-types poc/map/e2e/m4/ui/source-02/eligibility.mjs, and BASE_URL=http://127.0.0.1:49499 node poc/map/e2e/m4/ui/source-02/check.mjs against the existing local server and permitted cache. Also run python3 -B -m unittest discover -s tests and git diff --check.

No provider downloads, production writes or spending occurred. Shared integration belongs to #474 and release evidence to #475.

Navigation waits for the member panel to register. The open control observes the explorer options and remains disabled while the member script loads. Its click handler rechecks registration, cutoff and expiry. Cleanup disconnects the observer and cancels pending reads. A delayed-script browser regression holds the actual member bundle until eligibility is displayed, verifies the disabled control, then releases the bundle and opens the member map. This passes at both viewport widths.
