"""Opt-in WN3 SDK recipes; import/default execution makes no service request."""
RUN = '2026-08-26T00:00:00Z'  # documentation example, coverage unverified
def sql(project, dataset):
    # Identifiers cannot be query parameters. Restrict caller configuration.
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]+', project) or not re.fullmatch(r'[A-Za-z0-9_]+', dataset):
        raise ValueError('Invalid project or dataset identifier')
    return f'''WITH sites AS (
      SELECT 'St Johns' site, ST_GEOGPOINT(-52.71,47.56) point UNION ALL
      SELECT 'Whitbourne', ST_GEOGPOINT(-53.55,47.42))
    SELECT s.site,t.init_time,ST_ASTEXT(t.geography) geography,
           f.time,f.hours,f.total_cloud_cover_mean
    FROM `{project}.{dataset}.weathernext_3_0_0_0p1deg` t
    JOIN sites s ON ST_DWITHIN(t.geography,s.point,15000)
    CROSS JOIN UNNEST(t.forecast) f
    WHERE t.init_time=@run AND f.hours IN (1,2,3)
    QUALIFY ROW_NUMBER() OVER(PARTITION BY s.site,f.hours
      ORDER BY ST_DISTANCE(t.geography,s.point),ST_ASTEXT(t.geography))=1
    ORDER BY site,hours'''



def bigquery_summary(project, dataset, location, maximum_bytes, execute=False):
    from google.cloud import bigquery
    if maximum_bytes <= 0: raise ValueError('positive approved byte cap required')
    client=bigquery.Client(project=project)
    config=bigquery.QueryJobConfig(use_legacy_sql=False, dry_run=not execute,
        use_query_cache=False, maximum_bytes_billed=maximum_bytes,
        query_parameters=[bigquery.ScalarQueryParameter('run','TIMESTAMP',RUN)])
    job=client.query(sql(project,dataset),job_config=config,location=location)
    if not execute:return job.total_bytes_processed
    return [dict(row) for row in job.result(page_size=100,timeout=60)]


if __name__ == '__main__':
    print('No requests made. Read README.md before explicitly invoking functions.')
