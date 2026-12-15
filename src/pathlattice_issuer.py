"""Optional reviewed issuer RSS/Atom feeds. Candidate funding headlines, not verified funding rounds."""
import hashlib, ipaddress, re, socket, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urljoin
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError, URLError
from .pathlattice_ats import NoRedirect
from .pathlattice_public import obs

AGENT="PathLatticePublicResearch/1.0"
def check_url(url,host):
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname!=host or p.username or p.password or p.port not in (None,443):
        raise ValueError("expected reviewed issuer HTTPS host")
    return p
def get(url,host):
    check_url(url,host)
    if not all(ipaddress.ip_address(x[4][0]).is_global for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)):
        raise PermissionError("nonpublic host")
    try:
        with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":AGENT}),timeout=20) as r:
            body=r.read(2_000_001)
            if len(body)>2_000_000: raise ValueError("feed size limit")
            return body
    except HTTPError as e:
        if e.code in (401,403,429): raise PermissionError("HTTP "+str(e.code)) from e
        if e.code>=500: raise ConnectionError(str(e.code)) from e
        raise
    except URLError as e: raise ConnectionError(str(e)) from e
def parse_feed(payload,cfg):
    if b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper(): raise ValueError("unsafe XML")
    root=ET.fromstring(payload)
    def local(tag): return tag.rsplit("}",1)[-1]
    out=[]
    for item in root.iter():
        if local(item.tag) not in {"entry","item"}: continue
        fields={local(x.tag):x for x in item}
        def field(k): return "".join(fields[k].itertext()).strip() if k in fields else ""
        title=field("title")
        if not re.search(r"\b(funding|financing|raises?|investment|series [a-f]|capital round)\b",title,re.I): continue
        links=[x for x in item if local(x.tag)=="link" and x.attrib.get("rel","alternate")=="alternate"]
        if not links: continue
        url=urljoin(cfg["url"],links[0].attrib.get("href") or (links[0].text or "").strip())
        check_url(url,cfg["host"])
        rawdate=field("published") or field("pubDate") or field("updated")
        if not rawdate: continue # undated items not counted
        try: dt=datetime.fromisoformat(rawdate.replace("Z","+00:00"))
        except ValueError: dt=parsedate_to_datetime(rawdate)
        if not dt.tzinfo: raise ValueError("undated timezone")
        iso=dt.astimezone(timezone.utc).isoformat()
        out.append(obs("P04","issuer:"+url,url,iso,{"issuer":cfg["issuer"],"headline":title,
            "classification":"funding_headline_candidate_requires_full_release_review","event_time_kind":"feed_timestamp"},
            "announcement_candidate","event",title[:400]))
    return out
def issuer_feed(cfg,fetch=None):
    if cfg.get("permission_confirmed") is not True or not cfg.get("issuer") or not cfg.get("permission_basis"):
        raise PermissionError("explicit issuer feed permission required")
    host=cfg["host"]
    check_url(cfg["url"],host)
    fetch=fetch or (lambda url:get(url,host))
    robots=RobotFileParser()
    robots.parse(fetch("https://"+host+"/robots.txt").decode("utf-8").splitlines())
    if not robots.can_fetch(AGENT,cfg["url"]): raise PermissionError("robots denied")
    time.sleep(max(1,robots.crawl_delay(AGENT) or 0))
    return parse_feed(fetch(cfg["url"]),cfg)
