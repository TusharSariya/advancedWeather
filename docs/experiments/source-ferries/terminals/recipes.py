"""Local native JSON reader. No network execution."""
def read(value):
    if not isinstance(value, list):
        raise ValueError('expected terminal list')
    for row in value:
        if not isinstance(row, dict) or not isinstance(row.get('Id'), str):
            raise ValueError('terminal identity missing')
        if 'LastUpdated' in row and type(row['LastUpdated']) is not int:
            raise ValueError('invalid Unix time')
    return value
