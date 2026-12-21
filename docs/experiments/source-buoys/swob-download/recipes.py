"""Offline path/opaque XML recipes."""
import re
from datetime import datetime
from xml.etree import ElementTree
def request_url(day, station, filename):
    datetime.strptime(day,'%Y%m%d')
    if not re.fullmatch(r'(?:[0-9]{5}|[0-9]{7})',station):
        raise ValueError('station')
    prefix=f'{day[:4]}-{day[4:6]}-{day[6:]}'
    if not re.fullmatch(re.escape(prefix)+r'-[0-9]{4}-'+station+r'-AUTO-swob\.xml',filename):
        raise ValueError('filename')
    datetime.strptime(filename[:15],'%Y-%m-%d-%H%M')
    return f'https://dd.meteo.gc.ca/today/observations/swob-ml/marine/moored-buoys/{day}/{station}/{filename}'
def parse_local(text):
    return ElementTree.fromstring(text)
if __name__=='__main__':
    print('Offline only. Provide discovered identifiers to request_url and local XML to parse_local.')
