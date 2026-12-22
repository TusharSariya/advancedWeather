# RDPS astronomy map inspection

For #501 and #455. Optical conditions now adds town markers for the retained seeing codes and gates reads against the selected provider hour. The panel retains both seeing and transparency codes, native cell indices, atmospheric level, initialization, receipt and original validity. Category meanings remain unqualified.

At December 22, 2026 21:30 NST the cache returns seeing codes 2 and 1 and transparency 0 at both towns. Markers locate the public town anchors. The current API omits native cell coordinates, so exact native footprints remain unavailable and this limitation is displayed.

Open Provider forecast, choose 21:30 NST, then select Optical conditions and Read retained astronomy evidence. Keyboard marker activation selects the town and focuses its evidence. An unsupported hour clears markers. Changing source while a read is delayed discards that response.

Run the local server on port 49501 with the existing cache, then run the following from the repository root.

```sh
node poc/map/e2e/m4/ui/source-04/check.mjs
npm run build --prefix poc/map/web
git diff --check
```

The browser test accepts BASE_URL. Chrome at 320 and 1280 pixels passed raw-value, selected-hour, keyboard marker, delayed-response and overflow checks with zero external requests. The production build passed. No acquisition, campaign writes or spending occurred. The older optics test assumes a read at an arbitrary hour and needs the explicit supported hour before that read.

Keep #501 open for exact native-coordinate evidence and final integrated source catalogue navigation under #474 and #475.
