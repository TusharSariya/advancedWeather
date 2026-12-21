# Selected file operations

Checked 2026-12-21 against [provider implementation](https://github.com/ecmwf/ecmwf-opendata/blob/main/ecmwf/opendata/client.py). The standalone spec models index and GRIB GET operations for 0.25° IFS ensemble data. No requests executed.

Example index path is /20270109/18z/ifs/0p25/enfo/20270109180000-6h-enfo-ef.index. GRIB uses the same base with .grib2. The client maps pf/cf to the shared ef file, then selects type and number in the index. Index rows have byte _offset and _length plus selection keys. The local reader checks positive lengths and nonnegative offsets. Wire index is newline-delimited JSON. GRIB is binary. SDK Result provides URLs, dates, target and size, which differs from wire data and from decoded field arrays.

[Examples](examples.json) bind synthetic success and failure bodies to exact methods and statuses. Binary samples are placeholders, not decoder fixtures. Range headers and native layouts require local tests beyond the body validator. Error text and MIME are host-dependent and unverified. Text/plain for index is a declared profile assumption. Optional Range selects bytes, with 206 Content-Range to validate. No pagination or query fields.

[Recipe](recipes.py) retrieves through ecmwf-opendata only after explicit opt-in. Import and default execution are offline. The SDK translates request fields into paths/index filters. Missing parameter or member, 404, 429, truncated GRIB and unknown receipt must stop selection. Bounded retries never establish completeness. UTC run, lead unit, member, parameter, grid and GRIB bitmap remain mandatory downstream metadata. Publication and revision evidence remain gaps.

Anonymous ECMWF access is the baseline. Mirror URL/auth mechanisms are delegated to the SDK and not claimed equivalent by this spec. Azure token negotiation is unverified here. Landing report records pricing, rights and SDK maintenance. No separate mirror API spec is fabricated.
