"""Read-only evidence gaps. Never converts retained archive counts into weather."""
from fastapi import APIRouter
VERSION = 1
router = APIRouter()
SOURCES = [
    {'id':'aviation','status':'blocked','reason':'No retained native report with complete receipt; TGFTP third-party rights unconfirmed.'},
    {'id':'eccc-hourly','status':'validation-only','reason':'November 2026 archive: CYYT 719, CYQX 718 usable visibility hours; complete receipt unknown.'},
    {'id':'ghcnh','status':'blocked','reason':'No permitted native observation retained.'},
    {'id':'igra','status':'blocked','reason':'No permitted sounding retained; upper-air cannot substitute surface visibility.'},
    {'id':'buoys','status':'blocked','reason':'No discovered SWOB object or verified native QC; seasonal absence is unknown, not calm.'},
]

@router.get('/evidence')
def evidence():
    return {'version':1,'sources':SOURCES,'stations':[],
            'anchors':[{'id':'st-johns','latitude':47.56,'longitude':-52.71},
                       {'id':'whitbourne','latitude':47.42,'longitude':-53.55}],
            'baseline':'Retained archive counts unchanged: 1437 usable hours. No station proxy establishes a site outcome.',
            'acquisition':'disabled','initializationUtc':None,'releaseUtc':None,'fullReceiptUtc':None}
