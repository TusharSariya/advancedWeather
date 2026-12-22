# Aviation source view

Refs #509. Part of #455. Handoff to #474 and #475.

Open Source catalogue, Inspect local catalogue, Aviation Weather Center, Open source view. The report selector explains METAR observation time and TAF issue/validity semantics independently. The retained forecast reference stays visible in UTC and America/St_Johns.

The existing local observations evidence endpoint reports aviation blocked because a native report with complete receipt is absent and third-party rights remain unconfirmed. Inspection displays that reason and keeps observed visibility, ceiling, TAF groups, station position, distance and quality unknown. It does not borrow ECCC archive data or draw an unverified airport marker. A qualified native interface remains necessary for positive rendering. No acquisition, storage, cost or private-data changes occurred.

Verification uses npm run build --prefix poc/map/web and BASE_URL=http://127.0.0.1:49509 node poc/map/e2e/m4/ui/source-12/check.mjs with the local launcher. Chrome at 320 and 1280 pixels checks catalogue navigation, keyboard report switching, independent observation/forecast labels, denied local response, cleanup, preserved forecast clock and overflow. All external browser requests are blocked and counted. These are UI and injected failure checks, with no real METAR/TAF observation assertions.

Keep real report decoding, censored visibility, expired forecast handling, station plotting and receipt-qualified replay checks open until permitted data and a local native contract are available. Shared Stations navigation remains a handoff to #474.
