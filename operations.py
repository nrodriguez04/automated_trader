"""One-command local paper service; independent subprocesses and durable job state."""
import argparse,json,os,sys,time,subprocess,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from trader import config
from disclosures import atomic_json
try:from zoneinfo import ZoneInfo
except ImportError:ZoneInfo=None

ROOT=Path(__file__).parent
def now():return datetime.now(timezone.utc).isoformat()

class WorkerLock:
    """OS lock (released on process death); same data directory only."""
    def __init__(self,path):
        self.f=open(path,"a+b")
    def __enter__(self):
        self.f.seek(0);self.f.write(b"1");self.f.flush();self.f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(self.f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.f.close();raise RuntimeError("Another supervisor is active in this data directory") from None
        return self
    def __exit__(self,*_):self.f.close()

def schedule_due(local,last,kind,time_text="07:00"):
    if local.weekday()>=5:return False
    if (local.hour,local.minute)<tuple(map(int,time_text.split(":"))):return False
    key=local.date().isoformat() if kind!="13f" else f"{local.year}-{local.month:02d}"
    # Check monthly for newly released quarterly holdings; no assumption about filing day.
    return last!=key

def check(c,alerts=False):
    required={"market_data":bool(os.getenv("APCA_API_KEY_ID") and os.getenv("APCA_API_SECRET_KEY")),"sec_identity":bool(os.getenv("SEC_IDENTITY")),"discord":bool(os.getenv("DISCORD_WEBHOOK_URL"))}
    print(json.dumps({"mode":"PAPER ONLY","credentials_present":required,"alerts_requested":alerts,"symbols":c["symbols"],"starting_cash":c["starting_cash"]},indent=2))
    return required

def supervise(c,args):
    data=Path(args.data).resolve();data.mkdir(parents=True,exist_ok=True)
    status_path=data/"operations.json"
    try:tz=ZoneInfo(c["insider_digest_timezone"])
    except Exception:raise RuntimeError("Install free tzdata: python -m pip install tzdata") from None
    credentials=check(c,args.send_discord)
    if not credentials["market_data"]:raise RuntimeError("Set Alpaca paper market-data credentials first")
    if args.send_discord and not (credentials["discord"] and credentials["sec_identity"]):raise RuntimeError("SEC identity and Discord webhook required to enable alerts")
    try:state=json.loads(status_path.read_text())
    except (OSError,ValueError):state={}
    state.update({"mode":"PAPER ONLY","started":now(),"heartbeat":now(),"send_discord":args.send_discord})
    jobs={};next_retry={};db=data/"market.db"
    global_opts=["--config",str(Path(args.config).resolve())] if args.config else []
    def launch(name,command,key=None):
        log=open(data/(name+".log"),"a",encoding="utf-8")
        try:p=subprocess.Popen([sys.executable,*command],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        finally:log.close()
        jobs[name]=(p,key);state[name]={"status":"running","started":now(),"last_success":state.get(name,{}).get("last_success")}
    with WorkerLock(data/"supervisor.lock"):
        stop_file=data/"stop.request"
        stop_file.unlink(missing_ok=True)
        state.pop("stopped",None)
        try:
            while not stop_file.exists():
                for name,(p,key) in list(jobs.items()):
                    code=p.poll()
                    if code is None:continue
                    del jobs[name];prior=state.get(name,{})
                    state[name]={"status":"complete" if code==0 else "failed","exit_code":code,"finished":now(),"last_success":key if code==0 else prior.get("last_success")}
                    next_retry[name]=time.monotonic()+(60 if name in ("market","dashboard") else 900)
                for name,action in (("market","run"),("dashboard","dashboard")):
                    if name not in jobs and time.monotonic()>=next_retry.get(name,0):launch(name,["trader.py",*global_opts,"--db",str(db),action])
                local=datetime.now(tz)
                day=local.date().isoformat();month=f"{local.year}-{local.month:02d}"
                specs=[("house",["disclosures.py","house","--output",str(data/"house.json"),"--extract","--minimum",str(int(c["insider_min_value"]))],day,True),
                       ("13f",["disclosures.py","13f","--output",str(data/"13f.json")],month,credentials["sec_identity"]),
                       ("insider",["insider.py",*global_opts,"--state",str(data/"insider.db"),"--output",str(data/"insider.json")]+(["--send"] if args.send_discord else []),day,credentials["sec_identity"]),
                       ("research",["research_runner.py","--db",str(db),"--output",str(data/"research.json"),*global_opts],day,True)]
                for name,cmd,key,enabled in specs:
                    if name in ("insider","13f") and ({"insider","13f"}-{name}) & jobs.keys():continue
                    if name not in jobs and enabled and time.monotonic()>=next_retry.get(name,0) and schedule_due(local,state.get(name,{}).get("last_success"),name,c["insider_digest_time"]):launch(name,cmd,key)
                    if not enabled:state[name]={"status":"disabled: missing credentials"}
                state["heartbeat"]=now();atomic_json(status_path,state)
                time.sleep(10)
        except KeyboardInterrupt:pass
        finally:
            for p,_ in jobs.values():p.terminate()
            for p,_ in jobs.values():
                try:p.wait(timeout=8)
                except subprocess.TimeoutExpired:p.kill();p.wait()
            state["stopped"]=now();atomic_json(status_path,state)
            stop_file.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=["check","start","stop"]);p.add_argument("--config");p.add_argument("--data",default="data");p.add_argument("--send-discord",action="store_true");a=p.parse_args();c=config(a.config)
    if a.action=="check":check(c,a.send_discord)
    elif a.action=="stop":
        folder=Path(a.data);folder.mkdir(parents=True,exist_ok=True);(folder/"stop.request").touch();print("Stop requested; no live brokerage orders exist.")
    else:supervise(c,a)
if __name__=="__main__":main()
