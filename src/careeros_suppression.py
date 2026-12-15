"""Read-only private suppression adapter. Absence from a snapshot is NEVER clearance.
Do not upload this output or any private workbook to the public signal gateway.
"""
from pathlib import Path
from hashlib import sha256
from datetime import datetime, timezone
import re
from openpyxl import load_workbook

EMAIL=re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",re.I)
DOMAIN=re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,63}$",re.I)
def normalized(v): return str(v or "").strip().casefold()
def load_suppression(path):
    path=Path(path)
    before=sha256(path.read_bytes()).hexdigest()
    emails=set();domains=set();aliases=set(); counts={}
    b=load_workbook(path,read_only=True,data_only=True)
    def rows(sheet,headers):
        it=iter(b[sheet].values)
        keys=list(next(it))
        if any(k not in keys for k in headers): raise ValueError("unexpected private ledger schema: "+sheet)
        n=0
        for values in it:
            if not any(v is not None for v in values): continue
            n+=1
            yield dict(zip(keys,values))
        counts[sheet]=n
    def add(contact=None,domain=None,alias=None):
        for email in EMAIL.findall(str(contact or "")):
            email=email.casefold();emails.add(email);domains.add(email.split("@")[1])
        d=normalized(domain)
        if DOMAIN.fullmatch(d): domains.add(d)
        a=normalized(alias)
        if a:
            aliases.add(a)
            if DOMAIN.fullmatch(a): domains.add(a)
    try:
        for r in rows("Suppression",["Kind","Employer or alias","Email","Domain","State"]):
            # Every suppression kind is a conservative hold, including premium/excluded.
            add(r["Email"],r["Domain"],r["Employer or alias"])
        for r in rows("Sent Evidence",["Recipient","Domain","Gmail ID","Delivery state"]):
            add(r["Recipient"],r["Domain"])
        for r in rows("Active Conversations",["Employer","Contact","State"]):
            add(r["Contact"],alias=r["Employer"])
        for r in rows("Opportunity Pipeline",["Employer","Contact","State"]):
            if any(k in normalized(r["State"]) for k in ("duplicate","premium","excluded","sent","applied","response","interview","bounce")):
                add(r["Contact"],alias=r["Employer"])
    finally: b.close()
    after=sha256(path.read_bytes()).hexdigest()
    if before!=after: raise ValueError("ledger changed during read")
    return {"emails":sorted(emails),"employers":sorted(domains),"aliases":sorted(aliases),
        "source_sha256":before,"read_at":datetime.now(timezone.utc).isoformat(),
        "source_rows":counts,"clearance":"unknown_requires_current_version_and_independent_alias_history_review"}
