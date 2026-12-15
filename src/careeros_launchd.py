"""Generate (never install) independent macOS LaunchAgent configurations.
All jobs are disabled by default; private execution requires an explicit cutover.
"""
import argparse, os, plistlib, sys
from pathlib import Path
from .careeros_supervisor import SCHEDULE,PUBLIC

def generate(output,repo,python,home,private_execution=False):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    repo=Path(repo).resolve();python=Path(python).absolute();home=Path(home).resolve()
    records=[]
    for worker in SCHEDULE:
        scope="public" if worker in PUBLIC else "private"
        if scope=="private" and not private_execution:continue
        owner="PathLattice" if scope=="public" else "CareerOS"
        root=home/"Library/Application Support"/owner/"Supervisor"
        label="com.careeros.local."+worker
        args=[str(python),"-m","src.careeros_supervisor","--scope",scope,"--root",str(root),"--repo",str(repo),"tick",worker]
        if worker=="genlead":args.append("--local-execution")
        payload={"Label":label,"ProgramArguments":args,"WorkingDirectory":str(repo),
            "StartInterval":300,"RunAtLoad":True,"Disabled":True,
            "ProcessType":"Background","StandardOutPath":str(root/(worker+".out.log")),
            "StandardErrorPath":str(root/(worker+".err.log"))}
        target=output/(label+".plist")
        with target.open("wb") as f:plistlib.dump(payload,f)
        records.append((target,root))
    return records
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True)
    p.add_argument("--repo",default=str(Path(__file__).resolve().parents[1]))
    p.add_argument("--python",default=sys.executable)
    p.add_argument("--include-private-after-cutover",action="store_true")
    a=p.parse_args();os.umask(0o077)
    for path,root in generate(a.output,a.repo,a.python,Path.home(),a.include_private_after_cutover):
        print("Generated disabled:",path,"; create log directory:",root)
if __name__=="__main__":main()
