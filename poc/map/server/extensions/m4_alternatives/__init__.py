"""Documentation qualification, without remote reads or invented captures."""
from fastapi import APIRouter
VERSION = 1
router = APIRouter()

@router.get('/evidence')
def evidence():
    retained = replay()
    available = retained['status'] == 'retained-capture'
    return {'version': 1, 'realOverlapVerified': available, 'dataRequests': 0,
            'products': [
                {'name': 'ECMWF IFS', 'status': retained['status'], 'detail': 'Paired retained IFS comparison available.' if available else 'Paired retained IFS comparison unavailable.'},
                {'name': 'GEPS / REPS', 'status': 'qualification-required', 'detail': 'REPS removal planned early February 2028; GEPS successor resolution expected 15 km. Native cloud member capture unverified.'},
                {'name': 'ERA5', 'status': 'historical-only', 'detail': 'Reanalysis cannot be used as a forecast available at departure.'}]}

@router.get('/replay')
def replay():
    from m4.cache import CAMPAIGN_CACHE
    return read_replay(CAMPAIGN_CACHE)


from m4.alternatives.replay import read_replay

@router.get('/history')
def historical():
    from m4.cache import CAMPAIGN_CACHE
    from m4.alternatives.history import history
    return history(CAMPAIGN_CACHE)
