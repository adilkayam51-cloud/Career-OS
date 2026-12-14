from src.pathlattice_controller import Controller

def row(value=1):
    return dict(signal="P01",identity="fixture:vacancy",url="https://fixture.example/jobs",event_time="2026-01-01T00:00:00Z",value=value,unit="vacancy",period="2026-01",evidence="Synthetic fixture",permission="public_use_confirmed")

def test_resume(tmp_path):
    p=str(tmp_path/"pl.db")
    c=Controller(p,"run",["S001","S002"],["P01"])
    assert c.run(lambda s:[row()],max_sources=1)["pending"]==1
    c.close()
    c=Controller(p,"run",["S001","S002"],["P01"])
    calls=[]
    def fetch(s):
        calls.append(s)
        return [row()]
    r=c.run(fetch)
    assert calls==["S002"] and r["coverage_complete"]
    c.close()

def test_failure_continues(tmp_path):
    c=Controller(str(tmp_path/"pl.db"),"r",["S001","S002","S003"],["P01"])
    calls=[]
    def fetch(s):
        calls.append(s)
        if s=="S001": raise TimeoutError()
        if s=="S002": raise PermissionError()
        return [row()]
    r=c.run(fetch)
    assert calls.count("S001")==3 and r["failed"]==1 and r["blocked"]==1 and r["accessible"]==1
    assert not r["coverage_complete"]
    c.close()

def test_new_vs_repeat(tmp_path):
    p=str(tmp_path/"pl.db")
    for run,value,expected in [("r1",1,1),("r2",1,0),("r3",2,1)]:
        c=Controller(p,run,["S001"],["P01"])
        r=c.run(lambda s:[row(value),row(value)])
        assert r["observations"]==1 and r["new_observation_ids"]==expected
        c.close()

def test_permission_and_signal(tmp_path):
    c=Controller(str(tmp_path/"pl.db"),"r",["S001","S002"],["P01"])
    def fetch(s):
        r=row()
        if s=="S001": r["permission"]="unknown"
        else: r["signal"]="legacy"
        return [r]
    r=c.run(fetch)
    assert r["blocked"]==1 and r["failed"]==1 and r["observations"]==0
    c.close()

def test_empty_is_not_signal_coverage(tmp_path):
    c=Controller(str(tmp_path/"pl.db"),"r",["S001"],["P01"])
    r=c.run(lambda s:[])
    assert r["coverage_complete"] and r["observations"]==0 and r["signals_observed"]==0
    c.close()

def test_registry_immutable(tmp_path):
    import pytest
    p=str(tmp_path/"pl.db")
    c=Controller(p,"r",["S001"],["P01"])
    c.close()
    with pytest.raises(ValueError): Controller(p,"r",["S002"],["P01"])
