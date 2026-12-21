"""Offline XML reader and explicit opt-in client recipe."""
from xml.etree import ElementTree as ET
QUERY = "SELECT TOP 2 main_id, ra, dec FROM basic JOIN ident ON basic.oid=ident.oidref WHERE id='Vega'"
def read_record(text):
    root=ET.fromstring(text)
    infos=root.findall('.//{*}INFO')
    if any(i.get('name')=='QUERY_STATUS' and i.get('value')!='OK' for i in infos):
        raise ValueError('TAP error or overflow')
    return dict(fields=[dict(f.attrib) for f in root.findall('.//{*}FIELD')],
                params=[dict(f.attrib) for f in root.findall('.//{*}PARAM')],
                infos=[dict(i.attrib, text=i.text) for i in infos],
                rows=[[td.text for td in tr] for tr in root.findall('.//{*}TR')], raw_xml=text)

def read(text):
    return read_record(text)['rows']
def query_with_client():
    from astroquery.simbad import Simbad
    return Simbad.query_tap(QUERY)
if __name__=='__main__':
    print(QUERY)
