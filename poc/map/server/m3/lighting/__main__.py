import json
from pathlib import Path
from . import evaluate

root = Path(__file__).resolve().parents[5]
fixture = json.loads((root / 'docs/experiments/m3/lighting/fixture.json').read_text())
print(json.dumps([evaluate(site, heading, fixture['altitude_deg'], fixture['decision_utc'],
                          fixture['target_utc']) for site in fixture['sites']
                  for heading in fixture['headings_deg']], indent=2))
