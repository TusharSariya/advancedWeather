from fastapi import APIRouter, HTTPException
from m4.sky import sample as lookup
VERSION = 1
router = APIRouter()


@router.get('/sample')
def sample(site: str, validUTC: str, target: str = 'jupiter'):
    try:
        return lookup(site, validUTC, target)
    except (ValueError, KeyError, OSError) as error:
        raise HTTPException(422, 'Retained geometry unavailable or malformed') from error
