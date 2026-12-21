"""Offline request planning and metadata reading."""
def plan(record_id=16783265):
    return {'method':'GET','url':f'https://zenodo.org/api/records/{record_id}',
            'headers':{'Accept':'application/json','User-Agent':'advancedWeather-research/1.0'}}
def read(record):
    if type(record.get('id')) is not int:
        raise ValueError('missing numeric record id')
    if not isinstance(record.get('metadata'),dict):
        raise ValueError('missing metadata')
    return record
if __name__ == '__main__':
    print(plan())
