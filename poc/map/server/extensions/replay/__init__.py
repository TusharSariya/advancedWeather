"""Read-only retained M1 replay. No map-grid inputs."""
import json
from pathlib import Path
from fastapi import APIRouter, HTTPException

VERSION = 1
SCENE = 'jupiter-trip-m1'
ROOT = Path(__file__).resolve().parents[5]
TRACE = ROOT / 'docs/experiments/jupiter-trip-replay/expected.json'
router = APIRouter()


def load_replay(scene=SCENE, version=1, path=TRACE):
    if version != VERSION or scene != SCENE:
        raise ValueError('Unsupported version or mixed scene')
    retained = json.loads(path.read_text())
    if (len(retained.get('trace', {}).get('options', [])) != 3
            or retained.get('trace', {}).get('synthetic') is not True):
        raise ValueError('Absent retained trace')
    return {'version': 1, 'scene': SCENE, 'target': 'jupiter',
            'site_aliases': {'st-johns': 'stjohns', 'whitbourne': 'whitbourne'},
            'success_rule': {'continuous_minutes': 10},
            'assumptions': {'travel_minutes_each_way': 75, 'setup_minutes': 15,
                            'pack_up_minutes': 10, 'return_by_local': '01:00'},
            'provenance': 'docs/experiments/jupiter-trip-replay/expected.json',
            'retained': retained}


@router.get('')
def replay(scene: str = SCENE, version: int = 1):
    try:
        return load_replay(scene, version)
    except (ValueError, OSError) as error:
        raise HTTPException(422, 'Retained replay unavailable or unsupported request') from error
