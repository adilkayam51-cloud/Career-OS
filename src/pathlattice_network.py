"""Classify network failures without changing DNS, routing, TLS or provider controls."""
import socket
import ssl
from urllib.error import HTTPError, URLError

def classify(exc):
    chain=[]; current=exc
    while current is not None and id(current) not in {id(x) for x in chain}:
        chain.append(current)
        reason=getattr(current,"reason",None)
        current=reason if isinstance(reason,BaseException) else current.__cause__
    for e in chain:
        if isinstance(e,HTTPError):
            return ("http_"+str(e.code), e.code>=500)
        if isinstance(e,ssl.SSLError):
            return ("tls_error",False)
        if isinstance(e,socket.gaierror):
            return ("dns_resolution_failure",e.errno==socket.EAI_AGAIN)
        if isinstance(e,TimeoutError):
            return ("network_timeout",True)
    if isinstance(exc,PermissionError): return ("access_or_permission_denied",False)
    if isinstance(exc,(ConnectionError,URLError)): return ("connection_failure",True)
    return (type(exc).__name__,False)
