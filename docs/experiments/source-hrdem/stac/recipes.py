"""SDK recipe: no I/O on import or default execution."""
import argparse

def search(*, allow_network=False):
    if not allow_network:
        raise RuntimeError('Network opt-in required')
    from pystac_client import Client
    catalog = Client.open('https://datacube.services.geo.ca/stac/api/')
    return catalog.search(method='GET', collections=['hrdem-lidar'],
                          bbox=[-52.8,47.4,-52.6,47.7], limit=10,
                          max_items=10).item_collection().to_dict()

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--allow-network', action='store_true')
    args=parser.parse_args()
    if args.allow_network:
        print(search(allow_network=True))
    else:
        print('Offline default; no request made')
