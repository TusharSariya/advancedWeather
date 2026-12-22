"""Documentation qualification, without remote reads or invented captures."""
from fastapi import APIRouter
VERSION = 1
router = APIRouter()

@router.get('/evidence')
def evidence():
    return {'version': 1, 'realOverlapVerified': False, 'dataRequests': 0,
            'products': [
                {'name': 'ECMWF IFS', 'status': 'capture-required', 'detail': 'Total cloud cover documented. No verified paired town capture.'},
                {'name': 'GEPS / REPS', 'status': 'qualification-required', 'detail': 'REPS removal planned early February 2028; GEPS successor resolution expected 15 km. Native cloud member capture unverified.'},
                {'name': 'ERA5', 'status': 'historical-only', 'detail': 'Reanalysis cannot be used as a forecast available at departure.'}]}
