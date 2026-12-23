"""Run Avalon on loopback and report projected profile cache hits."""
import argparse
from collections import OrderedDict
import socket
import sys
import time


def deny_outbound(event, args):
    if event in {"socket.connect", "socket.sendto", "socket.sendmsg"}:
        if args[0].family not in {socket.AF_INET, socket.AF_INET6}:
            return
        if event in {"socket.sendto", "socket.sendmsg"}:
            try:
                if args[0].getpeername()[0] in {"127.0.0.1", "::1"} and args[1] is None:
                    return
            except OSError:
                pass
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                 "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto",
                 "socket.sendmsg"}:
        print("Outbound network attempt blocked", flush=True)
        raise PermissionError("Network access is blocked in this replay")


class ProfileCache(OrderedDict):
    def get(self, key, default=None):
        value = super().get(key, default)
        hit = value is not None and value["expires"] > time.time()
        print("Selected profile cache " + ("hit" if hit else "miss"), flush=True)
        return value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    sys.addaudithook(deny_outbound)

    import uvicorn
    from poc.map.server.app import create_app
    from poc.map.server.avalon import cell_profile

    cell_profile._profile_cache = ProfileCache()
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=True)
