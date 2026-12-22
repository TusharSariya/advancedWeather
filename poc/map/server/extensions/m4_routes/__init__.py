"""Read-only offline demonstration; no acquisitions or campaign-store writes."""
from fastapi import APIRouter, Query
from m4.routes import compare
VERSION = 1
router = APIRouter()

@router.get('/comparison')
def comparison(case: str = Query('missing', pattern='^(missing|stale|malformed|gate|fixture)$'), deadline: int = Query(240, ge=0, le=360)):
    return compare(case, deadline)
