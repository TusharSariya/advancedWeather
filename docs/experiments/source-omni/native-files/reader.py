"""Minimal local LRO extraction, never a HRO decoder."""
from datetime import datetime,timedelta,timezone
def read(line):
    words=line.split()
    if len(words)!=56:
        raise ValueError("Expected 56 LRO words")
    year,day,hour=map(int,words[:3])
    if not 0<=hour<24 or day<1:
        raise ValueError("Invalid date")
    date=datetime(year,1,1,tzinfo=timezone.utc)+timedelta(days=day-1,hours=hour)
    if date.year!=year:
        raise ValueError("Invalid day")
    value=float(words[16])
    return {"valid":date.isoformat(),"bz_gsm":None if value==999.9 else value,
            "units":"nT","cadence_s":3600}
