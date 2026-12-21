"""No requests by default or on import."""
def retrieve(*,allow_network=False):
    if not allow_network:raise RuntimeError("Explicit network authorization required")
    from obspy.clients.fdsn import Client
    from obspy import UTCDateTime
    client=Client("NRCAN")
    options=dict(network="C2",station="STJ",location="R0",channel="UFX",starttime=UTCDateTime("2026-12-20T23:00:00"),endtime=UTCDateTime("2026-12-20T23:01:00"))
    return client.get_stations(**options,level="response"),client.get_waveforms(**options)
if __name__=="__main__":print("Recipe only, no requests")
