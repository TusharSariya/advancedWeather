"""Offline default. Explicit query function requires network authorization."""
QUERY = "SELECT TOP 2 source_id,ref_epoch,ra,dec,pmra,pmdec,phot_g_mean_mag,bp_rp FROM gaiadr3.gaia_source ORDER BY source_id"
def query():
    from astroquery.gaia import Gaia
    return Gaia.launch_job(QUERY, output_format="csv").get_results()
if __name__ == "__main__":
    print(QUERY)
