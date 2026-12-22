from fastapi import APIRouter
from m4.wn3.summary import view
VERSION=1
router=APIRouter()

@router.get('/summary')
def summary(valid: str, field: str='total_cloud_cover', statistic: str='mean'):
    return view(valid,field,statistic)
