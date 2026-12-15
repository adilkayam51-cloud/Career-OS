"""Free local runner. No API keys, external LLM, or email sending.
Supply a private manifest of employer-approved public recruitment page URLs.
Only explicit recruitment inboxes are extracted; all unreviewed contacts remain pending.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from .genlead import Contact, Engine

AGENT = "GenLeadPersonalResearch/1.0"
EMAIL = re.compile(r"\b(?:careers?|jobs?|recruitment|recruiting|talent|hr|hiring)@[a-z0-9.-]+\.[a-z]{2,}\b", re.I)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.hidden+=1
        if tag=="a" and not self.hidden:
            href=dict(attrs).get("href") or ""
            if href.lower().startswith("mailto:"):
                self.parts.append(href[7:].split("?")[0])
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.hidden: self.hidden-=1
    def handle_data(self,data):
        if not self.hidden: self.parts.append(data)

def download(url):
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443):
        raise ValueError("HTTPS public source required")
    # Manifest is trusted local input, not untrusted web-supplied links.
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":AGENT}),timeout=15) as r:
        body=r.read(1_000_001)
        if len(body)>1_000_000: raise ValueError("page too large")
        return body.decode(r.headers.get_content_charset() or "utf-8",errors="replace")

def discover(entry,fetch=download):
    if entry.get("access_permitted") is not True:
        raise ValueError("source permission not confirmed")
    url=entry["url"]
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname:
        raise ValueError("invalid source")
    robots=RobotFileParser()
    robots.parse(fetch("https://"+p.netloc+"/robots.txt").splitlines())
    if not robots.can_fetch(AGENT,url):
        raise PermissionError("robots denied")
    time.sleep(max(1,robots.crawl_delay(AGENT) or 0))
    page=Page()
    page.feed(fetch(url))
    result=[]
    body=" ".join(page.parts)
    for match in EMAIL.finditer(body):
        email=match.group().lower()
        if email.split("@")[1]!=entry["employer"].lower():
            continue
        excerpt=body[max(0,match.start()-120):match.end()+120]
        result.append(Contact(email,entry["employer"],entry["lane"],url,
                              entry.get("role","unreviewed"),
                              datetime.now(timezone.utc).date().isoformat(),excerpt))
    return result

def screen(contact, snapshot):
    # A private ledger export can reject known records; absence alone is not clearance.
    if contact.email.casefold() in snapshot.get("emails",[]) or contact.employer.casefold() in snapshot.get("employers",[]):
        return "rejected","historical_suppression"
    # No inferred role/remote eligibility, no unreviewed auto-approval.
    return "pending","requires_current_ledger_and_hiring_evidence_review"

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("command",choices=["run","status"])
    ap.add_argument("--state",required=True)
    ap.add_argument("--run-id",required=True)
    ap.add_argument("--manifest")
    ap.add_argument("--suppression")
    ap.add_argument("--max-batches",type=int,default=100)
    args=ap.parse_args()
    os.umask(0o077)
    e=Engine(args.state,args.run_id)
    try:
        if args.command=="status":
            print(json.dumps(e.report("status"))); return
        if not args.manifest: ap.error("--manifest required for run")
        entries=json.loads(Path(args.manifest).read_text())
        snapshot=json.loads(Path(args.suppression).read_text()) if args.suppression else {}
        batches=[]
        for entry in entries:
            key=hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()
            def search(entry=entry):
                for attempt in range(3):
                    try: return discover(entry)
                    except (TimeoutError,OSError) as exc:
                        if getattr(exc,"code",None) in (401,403,429): raise
                        if attempt==2: raise
                        time.sleep(2**attempt)
            batches.append((key,search))
        result=e.run(batches,lambda c:screen(c,snapshot),max_batches=args.max_batches,
                     event=lambda stage,counts:print(json.dumps({"stage":stage,**counts}),flush=True))
        print(json.dumps(result),flush=True)
    finally:
        e.close()

if __name__=="__main__":
    main()
