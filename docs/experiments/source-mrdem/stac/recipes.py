"""Illustrative SDK-first recipe. Running/importing this file does no I/O."""
def discover(*, allow_network=False):
    if not allow_network:
        raise PermissionError('Explicit network authorization required')
    from pystac_client import Client
    client = Client.open('https://datacube.services.geo.ca/stac/api')
    if not client.conforms_to('ITEM_SEARCH'):
        raise ValueError('Item Search conformance unavailable')
    return [item.to_dict() for item in client.search(
        method='GET', collections=['mrdem-30'],
        bbox=[-53.56, 47.41, -52.70, 47.57], limit=1, max_items=1).items()]
