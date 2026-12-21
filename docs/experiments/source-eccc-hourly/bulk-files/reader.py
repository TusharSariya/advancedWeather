"""Synthetic selected-column CSV reader, not a full ECCC export adapter."""
import csv

def read(stream):
    rows=csv.DictReader(stream)
    required={'Climate ID','Date/Time (LST)','Visibility (km)','Visibility Flag'}
    if not required.issubset(rows.fieldnames or []):
        raise ValueError('missing required selected columns')
    result=[]
    for row in rows:
        value=row['Visibility (km)']
        result.append((row, None if value=='' else float(value)))
    return result
