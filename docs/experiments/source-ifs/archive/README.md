# Archive protocol gap

Checked 2026-12-21 against [ECMWF archive client](https://github.com/ecmwf/ecmwf-api-client). The provider documents registered archive retrieval, but current native job lifecycle, operational IFS entitlement and precise errors were not established. No OpenAPI or runnable remote archive recipe is proposed. An SDK submission dictionary alone cannot establish an HTTP contract.

Use ecmwf-api-client after entitlement and wire protocol review. Delivered GRIB needs the same product/time/grid verification described in the open-data report. Historical receipt cannot be inferred from an archive export. Local index samples and malformed range tests in the sibling folder illustrate file validation only.
