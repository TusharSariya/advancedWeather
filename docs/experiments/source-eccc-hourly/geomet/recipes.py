"""Opt-in bounded SDK recipe. Import and default execution make no requests."""
import argparse

def fetch(collection):
    from owslib.ogcapi.features import Features
    client = Features('https://api.weather.gc.ca', timeout=30,
                      headers={'User-Agent':'advanced-weather-research'})
    return client.collection_items('climate-'+collection, f='json', limit=1,
                                  CLIMATE_IDENTIFIER='8403505')

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--collection',choices=['stations','hourly'],default='stations')
    args=parser.parse_args()
    if args.execute:
        print(fetch(args.collection))
    else:
        print('Offline default. No request made. --execute requires separate authorization.')
