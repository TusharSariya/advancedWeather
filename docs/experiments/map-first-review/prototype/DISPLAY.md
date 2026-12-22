# Weather presentation

Issue #651 separates a layer's forecast model from its display. Both wind models offer independent arrows and speed numbers. Arrows point toward movement. WeatherNext 3 speed is the magnitude of its mean vector. HRDPS speed stays usable when direction is absent.

Cloud, humidity, temperature and precipitation can be the shaded map. Exactly one fill is active at a time, preserving basemap readability. Other layers retain optional numbers. The map opacity applies to the fill. Fixed legends show the rendered range, with values outside it saturated at the endpoint colour. Dry precipitation cells have no fill and remain numeric zero. Missing values remain gaps.

The local server consumes `grid_at(model, field, valid)` in UTC, with `/grid/model/field/hour` retaining the original four-hour replay. The surface modules validate local inputs. Imports and interactions cannot acquire provider records. WN3 humidity identifies its member-derived method. Precipitation identifies its interval in source details and displays three decimal places in town readings.

Run the server using the existing Python environment with NumPy and ecCodes and `PYTHONPATH=poc/map/server`. Supply the private basemap directory as documented in [BASEMAPS](BASEMAPS.md). The local replay service supplies cloud and WN3 wind. The native modules supply the remaining retained fields. Run `python -B -m unittest discover -s docs/experiments/map-first-review/prototype` for fixture checks.

Browser checks covered 1366, 390 and 320 pixel widths, model overrides, independent wind toggles, humidity and precipitation fill selection, and retained selection across Compare and Trip. Both towns retained actual readings. The shared timeline now spans 24 hours before the replay anchor through the latest retained forecast. Capture times are visible per layer while scrubbing. Indexed receipts appear during loading and actual source receipts replace them after qualification. The original four-hour sample remains a regression. Historical WN3 humidity derived from provider mean temperature and dew point is labelled separately from the available mean of 64 member humidities. Extended cloud and wind use provider statistics.

The legend samples each colour ramp at 17 stops. Numeric labels use distinct colours matching their legend names and sized backgrounds based on measured text width. Collision bounds include the whole label and the combined arrow/number height. Selected layers without a rendered fill or symbols say Readings only while preserving town and comparison values.
