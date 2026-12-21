"""Offline request plan and JSON reader. No network activity."""
import json
def read(text):
    return json.loads(text)
def request_plan():
    return {'method': 'GET', 'url': 'https://ccmc.gsfc.nasa.gov/DONKI-API/get/CME', 'params': {'startDate': '2027-01-08', 'endDate': '2027-01-10'}}
if __name__ == "__main__":
    print(request_plan())
