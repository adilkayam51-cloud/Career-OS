import socket, ssl
from urllib.error import HTTPError, URLError
from src.pathlattice_network import classify
from src.pathlattice_controller import Controller

def test_dns_and_tls_classification():
    assert classify(URLError(socket.gaierror(socket.EAI_AGAIN,"temporary"))) == ("dns_resolution_failure",True)
    assert classify(URLError(socket.gaierror(socket.EAI_NONAME,"unknown"))) == ("dns_resolution_failure",False)
    assert classify(URLError(ssl.SSLCertVerificationError("certificate"))) == ("tls_error",False)
    assert classify(HTTPError("https://example.org",429,"rate limit",None,None)) == ("http_429",False)

def test_failure_recorded_no_permanent_retry(tmp_path):
    c=Controller(str(tmp_path/"test.sqlite"),"network",["S065","S067"],["P06"])
    def fetch(source):
        if source=="S065": raise URLError(socket.gaierror(socket.EAI_NONAME,"unknown"))
        return []
    c.run(fetch)
    assert c.db.execute("SELECT status,attempts,reason FROM pl_tasks WHERE source='S065'").fetchone()==("failed",1,"dns_resolution_failure")
    assert c.report()["accessible"]==1
    c.close()
