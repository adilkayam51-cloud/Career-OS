import datetime as dt
import json
import plistlib
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
from src.careeros_supervisor import Queue, latest_slot, worker_lock, observe_private_events
from src.careeros_launchd import generate
from src.pathlattice_controller import Controller
from src.pathlattice_cadence import due_plan

IST=ZoneInfo("Asia/Kolkata")
def moment(hour,minute=0,day=15):
    return dt.datetime(2026,12,day,hour,minute,tzinfo=IST)
def activate(q,when):
    with q.db:q.db.execute("UPDATE supervisor_meta SET v=? WHERE k='activated_at'",(when.isoformat(),))

def test_slots_coalesce_and_restart(tmp_path):
    p=tmp_path/"q.sqlite";q=Queue(p,"public");activate(q,moment(0))
    first=q.schedule("pathlattice",moment(7,5))
    assert first==q.schedule("pathlattice",moment(7,10))
    second=q.schedule("pathlattice",moment(11,5))
    assert first!=second
    assert q.db.execute("SELECT status FROM tasks WHERE id=?",(first,)).fetchone()[0]=="coalesced"
    task=q.claim("pathlattice",moment(11,6))
    assert task["id"]==second
    assert q.claim("pathlattice",moment(11,6)) is None
    q.close()
    q=Queue(p,"public");q.recover("pathlattice",moment(11,10))
    assert q.db.execute("SELECT status FROM tasks WHERE id=?",(second,)).fetchone()[0]=="interrupted"
    assert q.retry(second,moment(11,11))
    assert q.claim("pathlattice",moment(11,12))["id"]==second
    q.finish(second,"completed","fixture",moment(11,13))
    assert not q.retry(second,moment(11,15))
    q.close()

def test_scope_and_duplicate_events(tmp_path):
    q=Queue(tmp_path/"private.sqlite","private")
    ref="a"*64
    a=q.event("reviewed-public-signal",ref,moment(9))
    assert a==q.event("reviewed-public-signal",ref,moment(9,5))
    assert q.claim("genlead",moment(9,6))["id"]==a
    assert q.claim("tracker",moment(9,6)) is None
    with pytest.raises(ValueError):q.schedule("pathlattice",moment(9))
    q.close()
    q=Queue(tmp_path/"public.sqlite","public")
    with pytest.raises(ValueError):q.event("private-lead-staged",ref,moment(9))
    q.close()

def test_activation_and_ist_weekly(tmp_path):
    q=Queue(tmp_path/"q.sqlite","public");activate(q,moment(8))
    assert q.schedule("pathlattice",moment(8,1)) is None
    assert latest_slot("pathlattice",moment(15,15)).hour==15
    assert latest_slot("weekly-public",moment(9)).weekday()==0
    assert latest_slot("weekly-public",moment(9)).hour==19
    q.close()

def test_worker_lock(tmp_path):
    with worker_lock(tmp_path,"pathlattice") as a:
        assert a
        with worker_lock(tmp_path,"pathlattice") as b:assert not b
        with worker_lock(tmp_path,"genlead") as b:assert b

def test_cadence(tmp_path):
    p=tmp_path/"pl.sqlite"
    c=Controller(str(p),"first",["S001","S067","S096"],["P01"],registry_fingerprint="same")
    with c.db:
        c.db.execute("UPDATE pl_runs SET started='2026-12-15T00:00:00+00:00'")
        c.db.execute("UPDATE pl_tasks SET status='ok',updated='2026-12-15T00:00:00+00:00' WHERE source IN ('S001','S067')")
        c.db.execute("UPDATE pl_tasks SET status='blocked',updated='2026-12-15T00:00:00+00:00' WHERE source='S096'")
    c.close()
    c=Controller(str(p),"next",["S001","S067","S096"],["P01"],registry_fingerprint="same")
    with c.db:c.db.execute("UPDATE pl_runs SET started='2026-12-15T06:00:00+00:00' WHERE id='next'")
    result=due_plan(c,{"S001","S067","S096"},dt.datetime(2026,12,15,6,tzinfo=dt.timezone.utc))
    assert result["S001"]["due"] and not result["S067"]["due"]
    assert not result["S096"]["due"] and result["S096"]["next_due"] is None
    c.close()

def test_launchd_defaults_and_virtualenv_path(tmp_path):
    repo=tmp_path/"repo";repo.mkdir()
    python=tmp_path/"venv/bin/python"
    r=generate(tmp_path/"plists",repo,python,tmp_path)
    assert len(r)==2
    for f,_ in r:
        p=plistlib.loads(f.read_bytes())
        assert p["Disabled"] is True and p["StartInterval"]==300
        assert p["ProgramArguments"][0]==str(python)
        assert "public" in p["ProgramArguments"]
    all_jobs=generate(tmp_path/"all",repo,python,tmp_path,True)
    assert len(all_jobs)==5
    assert all(plistlib.loads(f.read_bytes())["Disabled"] for f,_ in all_jobs)

def test_review_event_observation(tmp_path):
    inbox=tmp_path/"Library/Application Support/CareerOS/review-inbox.sqlite"
    inbox.parent.mkdir(parents=True)
    with sqlite3.connect(inbox) as db:
        db.execute("CREATE TABLE review_inbox(id TEXT,stage TEXT)")
        db.execute("INSERT INTO review_inbox VALUES('opaque1','REVIEW_REQUIRED')")
    q=Queue(tmp_path/"q.sqlite","private")
    observe_private_events(q,"career-review",moment(10),tmp_path)
    observe_private_events(q,"career-review",moment(10,5),tmp_path)
    assert q.db.execute("SELECT count(*) FROM tasks").fetchone()[0]==1
    q.close()
