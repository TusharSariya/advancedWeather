"""Offline request plan and JSON reader. No network activity."""
import json
def read(text):
    return json.loads(text)
def request_plan():
    return {'method': 'GET', 'url': 'https://ccmc.gsfc.nasa.gov/CMESB-Earth/WS/get/predictions', 'params': {'CMEtimeStart': '2027-01-08', 'CMEtimeEnd': '2027-01-10', 'closeOutCMEsOnly': False, 'skipNoArrivalObservedCMEs': False, 'format': 'json'}}
if __name__ == "__main__":
    print(request_plan())
