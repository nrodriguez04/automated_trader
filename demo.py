"""Generate deterministic SYNTHETIC bars solely for testing; not market history."""
import csv, math
from datetime import datetime,timedelta,timezone
with open("demo.csv","w",newline="") as f:
    w=csv.writer(f);w.writerow(["symbol","ts","close","volume"])
    for i in range(100):
        ts=(datetime(2026,1,5,14,30,tzinfo=timezone.utc)+timedelta(minutes=5*i)).isoformat()
        for j,s in enumerate(["SPY","QQQ","IWM"]):
            w.writerow([s,ts,round(100+j*20+i*0.4+math.sin(i/7+j)*2,4),2000 if i%17==0 else 1000])
print("Created synthetic demo.csv")
