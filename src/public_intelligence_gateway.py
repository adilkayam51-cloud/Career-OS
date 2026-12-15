"""One-way local public-signal boundary. Review manifests are trusted local inputs,
not signed authorization. No candidate, mailbox or application data is accepted.
Signals are research hints only. They never authorize outreach or application.
"""
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
import re
from .pathlattice_controller import digest

SCHEMA="pathlattice-public-hints/1"
SIGNALS={f"P{i:02}" for i in range(1,21)}
ACTIONS={"research","recheck","deprioritize"}
def instant(s):
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("timezone required")
    return d.astimezone(timezone.utc)
def domain(v):
    if not isinstance(v,str): raise ValueError("invalid domain")
    v=v.lower().strip().rstrip(".")
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",v): raise ValueError("invalid employer domain")
    return v
def url(v):
    p=urlsplit(v)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (443,None) or p.fragment:
        raise ValueError("invalid public evidence URL")
    # Query-bearing links need separate explicit redaction/review; never publish signed URLs.
    if p.query: raise ValueError("query-bearing URL must be reviewed and normalized")
    return v
def freshness(signal):
    return timedelta(hours=48) if signal in {"P01","P02","P03","P07","P20"} else timedelta(days=30) if signal=="P04" else timedelta(days=7)
def publish(checkpoint,reviews,now=None):
    now=now or datetime.now(timezone.utc)
    if checkpoint["schema"]!="1.0.0-architecture" or not checkpoint["canonical_graph_loaded"]: raise ValueError("canonical registry not established")
    observations={o["observation_id"]:o for o in checkpoint["observations"]}
    if not isinstance(reviews,list): raise ValueError("review list required")
    out={}
    for review in reviews:
        if set(review)!={"observation_id","source_url","reviewed_at","expires_at","employer_domain","action","public_evidence_reviewed","reuse_permission_reviewed"}:
            raise ValueError("unexpected review fields")
        if review["public_evidence_reviewed"] is not True or review["reuse_permission_reviewed"] is not True: continue
        o=observations[review["observation_id"]]
        if o["signal"] not in SIGNALS or o["url"]!=review["source_url"] or o["permission"]!="public_use_confirmed": raise ValueError("review does not match source")
        observed=instant(o["observed_at"]); reviewed=instant(review["reviewed_at"]); expiry=instant(review["expires_at"])
        if not observed<=reviewed<=now<expiry: continue
        # Old corporate events cannot be revived by repeated retrieval.
        event=instant(o["event_time"])
        basis=observed if o["signal"] in {"P01","P02","P03","P07","P20"} else event
        if basis.year==1970 or basis>now or expiry>basis+freshness(o["signal"]): continue
        if review["action"] not in ACTIONS: raise ValueError("unknown research action")
        d=domain(review["employer_domain"]) if review["employer_domain"] else None
        item=dict(signal_id=digest([o["source_id"],o["identity"],o["signal"]]),observation_id=o["observation_id"],
                  canonical_signal_id=o["signal"],source_id=o["source_id"],source_url=url(o["url"]),
                  employer_domain=d,action=review["action"],observed_at=observed.isoformat(),
                  event_time=None if event.year==1970 else event.isoformat(),
                  reviewed_at=reviewed.isoformat(),expires_at=expiry.isoformat())
        out[item["signal_id"]]=item
    payload={"schema":SCHEMA,"generated_at":now.isoformat(),"signals":sorted(out.values(),key=lambda x:x["signal_id"])}
    return {**payload,"content_sha256":digest(payload)}
def consume(envelope,now=None):
    now=now or datetime.now(timezone.utc)
    if set(envelope)!={"schema","generated_at","signals","content_sha256"} or envelope["schema"]!=SCHEMA: raise ValueError("invalid envelope")
    payload={k:v for k,v in envelope.items() if k!="content_sha256"}
    if digest(payload)!=envelope["content_sha256"] or instant(envelope["generated_at"])>now: raise ValueError("invalid digest or time")
    allowed={"signal_id","observation_id","canonical_signal_id","source_id","source_url","employer_domain","action","observed_at","event_time","reviewed_at","expires_at"}
    result=[];seen=set()
    for item in envelope["signals"]:
        if set(item)!=allowed or item["canonical_signal_id"] not in SIGNALS or item["action"] not in ACTIONS: raise ValueError("invalid signal")
        url(item["source_url"])
        if item["employer_domain"]: domain(item["employer_domain"])
        observed=instant(item["observed_at"]); reviewed=instant(item["reviewed_at"]); expiry=instant(item["expires_at"])
        event=instant(item["event_time"]) if item["event_time"] else None
        basis=observed if item["canonical_signal_id"] in {"P01","P02","P03","P07","P20"} else event
        if not observed<=reviewed<=now or not basis or basis>now or expiry>basis+freshness(item["canonical_signal_id"]): raise ValueError("invalid freshness")
        if expiry>now and item["signal_id"] not in seen:
            result.append(item);seen.add(item["signal_id"])
    return result
def prioritize(entries,hints):
    """No new crawl targets from public input. Preserve all approved entries, both lanes,
    and interleave exploration with positive hints; negative hints only change order."""
    positive={x["employer_domain"] for x in hints if x["employer_domain"] and x["action"]=="research"}
    negative={x["employer_domain"] for x in hints if x["employer_domain"] and x["action"]=="deprioritize"}
    queues={}
    for lane in ("geo","remote"):
        group=[e for e in entries if e["lane"]==lane]
        high=[e for e in group if domain(e["employer"]) in positive-negative]
        normal=[e for e in group if e not in high]
        normal.sort(key=lambda e:domain(e["employer"]) in negative)
        merged=[]
        while high or normal:
            if high: merged.append(high.pop(0))
            if normal: merged.append(normal.pop(0))
        queues[lane]=merged
    result=[]
    while any(queues.values()):
        for lane in ("geo","remote"):
            if queues[lane]: result.append(queues[lane].pop(0))
    return result
