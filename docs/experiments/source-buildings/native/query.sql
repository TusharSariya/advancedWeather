-- Documentation-only local DuckDB recipe; NOT executed. Existing authorized
-- downloads only. Replace the local release directory explicitly.
LOAD spatial;
SELECT *, filename AS retained_file
FROM read_parquet('LOCAL_RELEASE/theme=buildings/type=building/*.parquet',
                  filename=true, hive_partitioning=true)
WHERE bbox.xmin <= -52.70 AND bbox.xmax >= -52.72
  AND bbox.ymin <= 47.57 AND bbox.ymax >= 47.55;
-- Repeat for type=building_part. Join building_id within the SAME release.
-- Whitbourne bbox: west=-53.56 south=47.41 east=-53.54 north=47.43.
-- A row-group overlap is a candidate filter; exact footprint intersection and
-- obstruction geometry require additional validation, outside this research.
