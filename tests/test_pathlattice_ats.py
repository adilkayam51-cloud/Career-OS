from src.pathlattice_ats import adapter, endpoint
from src.pathlattice_controller import Controller
import pytest

DATA={
"S001":{"jobs":[{"id":1,"title":"Engineer","absolute_url":"https://fixture.example/1","location":{"name":"India"},"updated_at":"2025-01-01T00:00:00Z"}],"meta":{"total":1}},
"S002":[{"id":"two","text":"Analyst","hostedUrl":"https://fixture.example/2","categories":{"location":"London"}}],
"S003":{"jobs":[{"title":"Nurse","jobUrl":"https://fixture.example/3","location":"Canada","publishedAt":"2025-01-01T00:00:00Z"},{"title":"Hidden","jobUrl":"https://fixture.example/4","isListed":False}]}}
def test_all_providers_persist_and_repeat(tmp_path):
    boards={s:[{"board":"fixture","permission_confirmed":True}] for s in DATA}
    urls={endpoint(s,"fixture"):p for s,p in DATA.items()}
    for rid,expected in [("first",3),("second",0)]:
        c=Controller(str(tmp_path/"state.db"),rid,DATA,["P01"])
        result=c.run(lambda s:adapter(s,boards,urls.__getitem__))
        assert result["coverage_complete"] and result["observations"]==3
        assert result["new_observation_ids"]==expected
        c.close()
def test_permission_before_fetch():
    with pytest.raises(PermissionError):
        adapter("S001",{"S001":[{"board":"fixture","permission_confirmed":False}]},lambda u:pytest.fail("network called"))
def test_incomplete_snapshot():
    with pytest.raises(ValueError):
        adapter("S001",{"S001":[{"board":"fixture","permission_confirmed":True}]},lambda u:{"jobs":[],"meta":{"total":10}})
def test_invalid_token():
    with pytest.raises(ValueError): endpoint("S001","../other")
