"""Bounded public-only connectivity acceptance test; no private configuration.
Run on an authorized standard CI runner or local Mac. Never schedule this in CI.
Uses three documented unauthenticated official APIs, at most two calls per source.
"""
import json, os, argparse
import sqlite3
import tempfile
from pathlib import Path
from .pathlattice_controller import Controller
from .pathlattice_public import public_adapter
from .pathlattice_snapshot import export_snapshot
from .pathlattice_local import atomic_json

CONFIG={
    "S065":[{"series":"LNS14000000","signal":"P06","definition":"US civilian unemployment rate, seasonally adjusted","unit":"percent","permission_confirmed":True}],
    "S067":[{"country":"IND","indicator":"SL.UEM.TOTL.ZS","signal":"P06","unit":"percent","permission_confirmed":True}],
    "S096":[{"path":"/skilled-worker-visa","permission_confirmed":True}],
}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--export',type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="pl-connectivity-") as d:
        state=Path(d)/"test.sqlite"
        c=Controller(str(state),"public-connectivity-smoke",CONFIG,["P06","P18"])
        try:
            for source,entries in CONFIG.items():
                c.scan(source,lambda sid:public_adapter(sid,CONFIG[sid]),retries=1)
            health=[]
            for sid,status,attempts,reason in c.db.execute("SELECT source,status,attempts,reason FROM pl_tasks ORDER BY source"):
                observations=c.db.execute("SELECT count(*) FROM pl_seen s JOIN pl_observations o ON o.id=s.observation WHERE s.run=? AND o.source=?",(c.run_id,sid)).fetchone()[0]
                health.append({"source_id":sid,"status":status,"attempts":attempts,"reason":reason,"observations":observations})
            result={"scope":"bounded official public API connectivity test; not a full registry run","report":c.report(),"sources":health,"database_integrity":c.db.execute("PRAGMA integrity_check").fetchone()[0]}
            if args.export:
                atomic_json(args.export,export_snapshot(c,"github-"+os.environ.get("GITHUB_RUN_ID","local")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")))
            print("PATHLATTICE_CONNECTIVITY_RECEIPT "+json.dumps(result,sort_keys=True),flush=True)
            return 0 if all(s["status"]=="ok" and s["observations"]>0 for s in health) else 2
        finally:c.close()
if __name__=="__main__":raise SystemExit(main())
