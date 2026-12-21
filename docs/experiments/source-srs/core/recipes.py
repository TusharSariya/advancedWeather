"""Offline request plan. SDK execution requires a separate operational caller."""
def plan():
    return {'name':'THEMIS_ASI_RAW','start':'2027-01-09T23:50:00','end':'2027-01-09T23:51:00','site_uid':'gill'}
def read_listing(value):
    if not isinstance(value['urls'],list) or value['count'] != len(value['urls']):
        raise ValueError('incomplete listing')
    return value
if __name__ == '__main__':
    print(plan())
