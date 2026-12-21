"""Local documented XML subset reader. No download implementation."""
import gzip
import io
import xml.etree.ElementTree as ET
def read_xml(payload, kind):
    if kind not in ('METAR','TAF'):
        raise ValueError('unsupported report kind')
    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
        text=stream.read(1000001)
    if len(text)>1000000 or b'<!DOCTYPE' in text or b'<!ENTITY' in text:
        raise ValueError('unsupported or oversized XML')
    root=ET.fromstring(text)
    if root.tag!='response' or root.find('errors/error') is not None:
        raise ValueError('invalid envelope')
    data=root.find('data')
    if data is None:
        raise ValueError('missing data')
    rows=list(data)
    if len(rows)!=int(data.attrib['num_results']):
        raise ValueError('truncated count')
    time='observation_time' if kind=='METAR' else 'issue_time'
    for row in rows:
        if row.tag!=kind or not row.findtext('station_id') or not row.findtext(time):
            raise ValueError('missing report identity')
    return rows
if __name__=='__main__':
    print('Local XML reader only. Supply an authorized saved gzip payload to read_xml.')
