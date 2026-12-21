"""Local decoding and optional Skyfield conversion. No network."""
import csv, io
def decode(row):
    value = dict(row)
    value['NORAD_CAT_ID'] = int(value['NORAD_CAT_ID'])
    for key in ('EPHEMERIS_TYPE','ELEMENT_SET_NO','REV_AT_EPOCH'):
        value[key]=int(value[key])
    for key in ('MEAN_MOTION','ECCENTRICITY','INCLINATION','RA_OF_ASC_NODE','ARG_OF_PERICENTER','MEAN_ANOMALY','BSTAR','MEAN_MOTION_DOT','MEAN_MOTION_DDOT'):
        value[key]=float(value[key])
    return value
def from_csv(text):
    return [decode(row) for row in csv.DictReader(io.StringIO(text))]
def skyfield_record(ts, row):
    from skyfield.api import EarthSatellite
    return EarthSatellite.from_omm(ts, row)
