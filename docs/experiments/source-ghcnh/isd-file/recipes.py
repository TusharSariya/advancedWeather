"""Local native ISD visibility slice only; no transport or import side effects."""
def read_record(record):
    record = record.rstrip('\n')
    if len(record) < 105 or not record[:4].isdigit() or len(record) != 105 + int(record[:4]):
        raise ValueError('ISD record length mismatch')
    raw = record[78:84]
    if not raw.isdigit():
        raise ValueError('Invalid visibility digits')
    value = int(raw)
    if value != 999999 and value > 160000:
        raise ValueError('Invalid visibility range')
    return {'station': record[4:15], 'date': record[15:23], 'time': record[23:27],
            'visibility_raw': raw, 'visibility_m': None if value == 999999 else value,
            'quality': record[84], 'variability': record[85], 'variability_quality': record[86],
            'censored': value == 160000, 'raw_record': record}

if __name__ == '__main__':
    print('Local-only recipe: import read_record and pass an authorized ASCII record; no network calls.')
