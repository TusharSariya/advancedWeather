"""Opt-in SDK recipe and offline XML reader. No requests on import."""
from xml.etree import ElementTree as ET
def read_listing(text):
    root=ET.fromstring(text)
    ns={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
    if root.tag != '{'+ns['s']+'}ListBucketResult':
        raise ValueError('listing required')
    truncated=root.findtext('s:IsTruncated',namespaces=ns)
    token=root.findtext('s:NextContinuationToken',namespaces=ns)
    if truncated not in ('true','false') or truncated=='true' and not token:
        raise ValueError('incomplete pagination')
    return [node.findtext('s:Key',namespaces=ns) for node in root.findall('s:Contents',ns)],token
def retrieve(key, *, allow_network=False):
    if not allow_network:
        raise RuntimeError('network disabled')
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    client=boto3.client('s3',config=Config(signature_version=UNSIGNED,retries={'mode':'standard','total_max_attempts':3}))
    return client.get_object(Bucket='noaa-goes19',Key=key)
