"""Offline by default. OWSLib construction performs discovery only when opted in."""
import xml.etree.ElementTree as ET
def layers(xml):
    root=ET.fromstring(xml)
    if root.tag.split("}")[-1]!="WMS_Capabilities":
        raise ValueError("service_exception_or_wrong_document")
    names=[n.text for n in root.iter() if n.tag.split("}")[-1]=="Name" and n.text]
    if not names:
        raise ValueError("missing_layers")
    return names
def discover(*,allow_network=False):
    if not allow_network:
        raise RuntimeError("network_opt_in_required")
    from owslib.wms import WebMapService
    return WebMapService("https://geo.weather.gc.ca/geomet",version="1.3.0")
