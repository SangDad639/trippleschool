"""Is this computer on the internet at all?

Asked only after a step failed, and again while the queue waits: with the connection gone every page looks broken or
signed out, and that must not use up a job's tries or put an account on hold (Engine._blame_connection).
Only opens a connection to sites the program uses anyway. Nothing is sent.
"""
import socket
from urllib.request import getproxies

PLACES = (("www.facebook.com", 443), ("www.youtube.com", 443), ("shopee.co.th", 443))
TIMEOUT = 3


def online(places=PLACES, timeout: float = TIMEOUT) -> bool:
    """True as soon as one place answers. Behind a proxy a direct connection proves nothing, so it is not doubted."""
    if {"http", "https"} & set(getproxies()):
        return True
    for place in places:
        try:
            with socket.create_connection(place, timeout):
                return True
        except OSError:
            continue
    return False
