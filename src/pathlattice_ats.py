"""Public ATS adapters. Only explicitly authorized employer boards; no application actions."""
import json
import re
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit

PROVIDERS={"S001":"greenhouse","S002":"lever","S003":"ashby"}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def endpoint(source,board):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}",board):
        raise ValueError("invalid employer board token")
    return {
        "S001":f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
        "S002":f"https://api.lever.co/v0/postings/{board}?mode=json",
        "S003":f"https://api.ashbyhq.com/posting-api/job-board/{board}",
    }[source]

def fetch_json(url):
    try:
        with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"PathLatticePublicResearch/1.0","Accept":"application/json"}),timeout=15) as response:
            raw=response.read(8_000_001)
            if len(raw)>8_000_000: raise ValueError("response size limit")
            return json.loads(raw)
    except HTTPError as e:
        if e.code in (401,403,429): raise PermissionError(f"HTTP {e.code}; no retry this cycle") from e
        if e.code>=500: raise ConnectionError(f"HTTP {e.code}") from e
        raise
    except URLError as e:
        raise ConnectionError(str(e)) from e

def normalize(source,board,payload,observed):
    if source not in PROVIDERS: raise ValueError("unsupported provider")
    jobs=payload if source=="S002" else payload["jobs"]
    if not isinstance(jobs,list): raise ValueError("invalid jobs response")
    if source=="S001" and payload.get("meta",{}).get("total",len(jobs))!=len(jobs):
        raise ValueError("incomplete Greenhouse snapshot")
    rows=[]
    for job in jobs:
        if source=="S001":
            ident,title,url=job["id"],job["title"],job["absolute_url"]
            location=job.get("location",{}).get("name")
            stamp=job.get("updated_at")
            time_kind="provider_updated_at"
        elif source=="S002":
            ident,title,url=job["id"],job["text"],job["hostedUrl"]
            location=job.get("categories",{}).get("location")
            stamp=None
            if job.get("createdAt") is not None:
                stamp=datetime.fromtimestamp(job["createdAt"]/1000,timezone.utc).isoformat()
            time_kind="provider_created_at"
        else:
            if job.get("isListed") is False: continue
            title,url=job["title"],job["jobUrl"]
            ident=job.get("id") or urlsplit(url).path
            location=job.get("location")
            stamp=job.get("publishedAt")
            time_kind="provider_published_at"
        if not ident or not title or urlsplit(url).scheme!="https" or not urlsplit(url).hostname:
            raise ValueError("missing vacancy identity or evidence")
        # Unknown dates remain unknown. This stable epoch is explicitly a sentinel,
        # not a posting date; it prevents rediscovery from becoming artificial inflow.
        event=stamp or "1970-01-01T00:00:00Z"
        rows.append(dict(signal="P01",identity=f"{PROVIDERS[source]}:{board}:{ident}",
            url=url,event_time=event,
            value={"title":title,"location":location,"status":"listed",
                   "event_time_kind":time_kind if stamp else "unknown_sentinel"},
            unit="listed_vacancy_snapshot",period="provider_snapshot",
            evidence=f"Public {PROVIDERS[source]} listing: {title}; location: {location or 'not supplied'}",
            permission="public_use_confirmed"))
    return rows

def adapter(source,boards,fetch=fetch_json):
    """boards must be explicitly permission-reviewed; coverage is scoped to these boards."""
    entries=boards.get(source,[])
    if not entries: raise PermissionError("no reviewed employer boards configured")
    result=[]
    for entry in entries:
        if entry.get("permission_confirmed") is not True:
            raise PermissionError("board permission not confirmed")
        board=entry["board"]
        result.extend(normalize(source,board,fetch(endpoint(source,board)),datetime.now(timezone.utc)))
    return result
