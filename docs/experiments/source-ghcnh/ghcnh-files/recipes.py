"""Local PSV reader only. No requests on import or execution."""
import csv

def read_psv(stream, expected_columns=329):
    reader = csv.DictReader(stream, delimiter='|')
    if not reader.fieldnames or len(reader.fieldnames) != expected_columns or len(set(reader.fieldnames)) != expected_columns:
        raise ValueError('Unexpected or duplicated PSV columns')
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError('Incomplete PSV row')
    return rows

if __name__ == '__main__':
    print('Local-only: pass an authorized file to read_psv; remote retrieval not implemented.')
