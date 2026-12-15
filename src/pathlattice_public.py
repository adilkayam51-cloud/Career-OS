"""Public statistics, filings, capital-offering and policy adapters.
No private inputs, paid APIs or inference of hiring from corporate announcements.
"""
import json, re, time, math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from .pathlattice_ats import NoRedirect

UNKNOWN="1970-01-01T00:00:00Z"
def token(s,pattern):
    if not isinstance(s,str) or not re.fullmatch(pattern,s): raise ValueError("invalid identifier")
    return s
def request_json(url,agent="PathLatticePublicResearch/1.0"):
    if urlsplit(url).scheme!="https" or urlsplit(url).hostname not in {"api.bls.gov","api.worldbank.org","data.sec.gov","www.gov.uk"}:
        raise ValueError("unapproved API host")
    try:
        time.sleep(1)
        with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":agent,"Accept":"application/json"}),timeout=20) as r:
            raw=r.read(8_000_001)
            if len(raw)>8_000_000: raise ValueError("response size limit")
            return json.loads(raw)
    except HTTPError as e:
        if e.code in (401,403,429): raise PermissionError("HTTP "+str(e.code)+"; stop this source for this cycle") from e
        if e.code>=500: raise ConnectionError("HTTP "+str(e.code)) from e
        raise
    except URLError as e: raise ConnectionError(str(e)) from e
def stamp(v):
    if not v: return UNKNOWN
    return v+"T00:00:00Z" if len(v)==10 else v
def obs(signal,identity,url,event,value,unit,period,evidence):
    return dict(signal=signal,identity=identity,url=url,event_time=stamp(event),value=value,
                unit=unit,period=period,evidence=evidence,permission="public_use_confirmed")
def number(v):
    try: d=Decimal(str(v))
    except InvalidOperation: raise ValueError("non-numeric observation")
    if not d.is_finite(): raise ValueError("nonfinite observation")
    return str(d)
def bls(source,cfg,fetch):
    series=token(cfg["series"],r"[A-Za-z0-9]{5,40}")
    # Explicit reviewed metadata mandatory; API v1 does not provide series definitions.
    signal=cfg["signal"]
    if signal not in {"P06","P12","P13","P19"}: raise ValueError("invalid statistic signal")
    if not cfg.get("definition") or not cfg.get("unit"): raise ValueError("series metadata required")
    url="https://api.bls.gov/publicAPI/v1/timeseries/data/"+series
    p=fetch(url)
    if p["status"]!="REQUEST_SUCCEEDED": raise ValueError("BLS request unsuccessful")
    data=p["Results"]["series"]
    if len(data)!=1 or data[0]["seriesID"]!=series: raise ValueError("series mismatch")
    return [obs(signal,"BLS:"+series,url,None,{"number":number(x["value"]),"definition":cfg["definition"],"event_time_kind":"release_unknown","footnotes":x.get("footnotes",[])},cfg["unit"],x["year"]+"-"+x["period"],"BLS series "+series+" "+cfg["definition"]) for x in data[0]["data"] if x["period"]!="M13" and x["value"] not in ("-",None)]
def worldbank(cfg,fetch):
    country=token(cfg["country"],r"[A-Z]{2,3}")
    indicator=token(cfg["indicator"],r"[A-Z0-9.]{3,60}")
    if cfg["signal"] not in {"P06","P12","P13","P19"} or not cfg.get("unit"): raise ValueError("metadata required")
    url=f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator}?format=json&per_page=100"
    p=fetch(url)
    if not isinstance(p,list) or len(p)!=2 or not isinstance(p[1],list): raise ValueError("invalid WB response")
    if int(p[0]["pages"])>1: raise ValueError("paginated response; incomplete snapshot")
    rows=[]
    for x in p[1]:
        if x["indicator"]["id"]!=indicator: raise ValueError("indicator mismatch")
        if x.get("value") is None: continue
        rows.append(obs(cfg["signal"],f"WB:{country}:{indicator}",url,None,{"number":number(x["value"]),"definition":x["indicator"]["value"],"country":x["country"]["value"],"event_time_kind":"release_unknown"},cfg["unit"],x["date"],"World Bank indicator "+indicator))
    return rows
def sec(cfg,fetch):
    cik=token(str(cfg["cik"]),r"[0-9]{1,10}").zfill(10)
    url="https://data.sec.gov/submissions/CIK"+cik+".json"
    p=fetch(url)
    if str(p["cik"]).zfill(10)!=cik: raise ValueError("CIK mismatch")
    f=p["filings"]["recent"]
    keys=("form","accessionNumber","filingDate")
    if len({len(f[k]) for k in keys})!=1: raise ValueError("filing array mismatch")
    out=[]
    for form,acc,date in zip(*(f[k] for k in keys)):
        if form not in {"D","D/A","8-K","8-K/A","10-K","10-Q","6-K","20-F"}: continue
        token(acc,r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
        link=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{acc}-index.htm"
        is_d=form in {"D","D/A"}
        value={"issuer":p["name"],"form":form,"accession":acc,"event_time_kind":"filing_date","classification":"offering_notice_not_funding_amount_or_hiring" if is_d else "filing_metadata_not_distress_or_hiring"}
        out.append(obs("P04" if is_d else "P16","SEC:"+acc,link,date,value,"filing_notice",date,"SEC "+form+" filing by "+p["name"]))
    return out
def govuk(cfg,fetch):
    # Explicitly constrained to the registry's UK Skilled Worker guidance path.
    path=cfg.get("path","/skilled-worker-visa")
    if path not in {"/skilled-worker-visa","/skilled-worker-visa/your-job","/skilled-worker-visa/knowledge-of-english","/skilled-worker-visa/how-much-it-costs","/skilled-worker-visa/eligibility"}:
        raise ValueError("unsupported guidance path")
    p=fetch("https://www.gov.uk/api/content"+path)
    if p["base_path"]!=path or p.get("withdrawn_notice"): raise ValueError("withdrawn or mismatched guidance")
    body=p.get("details",{}).get("body") or p.get("details",{}).get("parts")
    if not body: raise ValueError("no guidance body")
    checksum=sha256(json.dumps(body,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return [obs("P18","GOVUK:"+path,"https://www.gov.uk"+path,p.get("public_updated_at"),
        {"title":p["title"],"body_sha256":checksum,"event_time_kind":"public_update" if p.get("public_updated_at") else "unknown_sentinel","classification":"guidance_update_not_legal_effective_date"},
        "guidance_version","current","GOV.UK guidance: "+p["title"])]
def public_adapter(source,entries,fetch=None,sec_agent=None):
    if not entries: raise PermissionError("no reviewed configuration")
    out=[]
    for cfg in entries:
        if cfg.get("permission_confirmed") is not True: raise PermissionError("unreviewed source")
        if source=="S091":
            if fetch is None and (not sec_agent or "@" not in sec_agent): raise PermissionError("SEC requires identifying contact in User-Agent")
            get=fetch or (lambda u:request_json(u,sec_agent))
            out.extend(sec(cfg,get))
        elif source in {"S063","S064","S065"}: out.extend(bls(source,cfg,fetch or request_json))
        elif source=="S067": out.extend(worldbank(cfg,fetch or request_json))
        elif source=="S096": out.extend(govuk(cfg,fetch or request_json))
        else: raise ValueError("unsupported public source")
    return out
