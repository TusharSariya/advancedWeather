from fastapi import APIRouter
from importlib import import_module
VERSION=1
router=APIRouter()
@router.get('/members')
def members(valid:str,field:str='total_cloud_cover',statistic:str='member-0'):
    return import_module('m4.wn3-display').view(valid,field,statistic)
