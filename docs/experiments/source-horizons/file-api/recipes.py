"""Documented multipart fallback; no packaged file SDK verified."""
from pathlib import Path

def submit(*, user_agent, allow_network=False):
    if not allow_network:
        raise RuntimeError('Explicit network opt-in required; review service policy first')
    if not user_agent.strip():
        raise ValueError('Application-specific User-Agent with contact required')
    import requests
    with Path(__file__).with_name('input.txt').open('rb') as stream:
        response = requests.post('https://ssd.jpl.nasa.gov/api/horizons_file.api',
                                 data={'format': 'json'}, files={'input': stream},
                                 headers={'User-Agent': user_agent}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if payload.get('error') or '$$SOE' not in payload.get('result', ''):
        raise ValueError('Unusable result')
    return payload  # Still requires full row, site, scale and metadata validation.

if __name__ == '__main__':
    print('Offline by default. submit is explicit opt-in only.')
