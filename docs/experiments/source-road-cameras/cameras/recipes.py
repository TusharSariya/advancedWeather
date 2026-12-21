"""Offline metadata reader. No image retrieval."""
def read(value):
    if not isinstance(value, list):
        raise ValueError('expected camera list')
    for row in value:
        if not isinstance(row.get('Id'), int) or not isinstance(row.get('Views'), list):
            raise ValueError('missing camera identity or views')
        for view in row['Views']:
            if not isinstance(view.get('Id'), int) or not isinstance(view.get('Url'), str):
                raise ValueError('invalid view')
    return value
