# Protected trip timeline

Issue #550, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Validation quality and explicitly read the fictional local validation. With an authorized fictional response, Inspect fictional trip timeline opens the protected view. Normal startup denies this operation. Direct panel navigation requires the authorized entry action.

The fictional frozen plan and actual arrival, parking, setup, teardown and return are shown as elapsed minutes. Delayed setup reduces a 60 minute planned observing window to 45 minutes, a loss of 15 minutes. Selecting an unrecorded setup leaves the actual window and lost minutes unknown. The original plan stays fixed. Access failures and observing outcomes remain unknown independently. Withdrawal, denied recheck and navigation clear the protected details. No real log is read or stored.

Production build and Chrome checks at 320 and 1280 pixels cover direct denial, explicit fictional opt-in, timing arithmetic, missing setup, withdrawal, authorization denial, keyboard use, cleanup and zero external requests. Tests mock only the fictional quality response locally. No private records, identifiers, URLs, exports or browser persistence are introduced.

Run npm run build --prefix poc/map/web, launch the local app on port 49550, then run node poc/map/e2e/m4/ui/source-53/check.mjs. BASE_URL selects another loopback server.

Hand off shared private navigation to #474 and combined release verification to #475. Real consented trip evidence, actual access failures and calibrated setup comparisons remain unavailable. Keep those checks open.
