"""Offline native JSON preservation."""
from datetime import datetime, timezone

def read(event, longitude, latitude):
    for station in event.get('Stations', []):
        if station.get('IsOwnStation') and station.get('Longitude') == longitude and station.get('Latitude') == latitude:
            instant = datetime.fromisoformat(station['EventTimeUtc']).replace(tzinfo=timezone.utc)
            uncertainty = station['ErrorInTimeSec']
            if uncertainty < 0:
                raise ValueError('negative uncertainty')
            return instant.isoformat(), uncertainty, event
    return None
