"""Private point-in-time capture for future shadow evaluation (never a Pages input)."""
from __future__ import annotations
from datetime import datetime,timezone
import json
from pathlib import Path
import pandas as pd
from cloud_live import atomic,encoded

FILENAME="shadow_observations.json"
HOUR=3_600_000
RETENTION=14*24*HOUR
MAX_CAPTURE_LAG=HOUR

def capture(root,asset,snapshot,prices,items,market_ok):
    """Freeze first available completed decision per bucket; do not backdate bars.

    Late/missing observations stay missing.  The actual availability time is
    recorded and must precede the next bar used for a fill or target.
    """
    path=Path(root)/FILENAME
    try: all_rows=json.loads(path.read_bytes())
    except FileNotFoundError:all_rows={}
    rows=all_rows.setdefault(asset,{})
    now=int(pd.Timestamp(snapshot["generated_at"]).timestamp()*1000)
    cutoff=now-RETENTION
    for a in list(all_rows):
        all_rows[a]={k:v for k,v in all_rows[a].items() if int(k)>=cutoff}
    rows=all_rows.setdefault(asset,{})
    by_hour={}
    end=snapshot["rows"][-1]["time"]
    for item in items:
        if not item["eligible"]:continue
        seen=int(pd.Timestamp(item["seen_at"]).timestamp()*1000)
        t=end-((end-seen)//HOUR)*HOUR+(HOUR if (end-seen)%HOUR==0 else 0)
        by_hour.setdefault(t,[]).append(float(item["score"]))
    for row in snapshot["rows"]:
        t=int(row["time"])
        if str(t) in rows or not t<=now<t+MAX_CAPTURE_LAG:continue
        key=pd.Timestamp(t,unit="ms",tz="UTC").isoformat()
        price=prices.get(key,{}) if market_ok else {}
        valid_price=(price.get("price") is not None and price.get("priceTime") is not None and
                     price.get("volume") is not None and price.get("priceOpenTime") is not None and
                     price["priceOpenTime"]<price["priceTime"]<=t and price["priceTime"]>t-HOUR)
        scores=by_hour.get(t,[])
        n=len(scores)
        coverage=bool(row["coverage_observed"])
        rows[str(t)]={"t":t,"available_at":now,"close":float(price["price"]) if valid_price else None,
            "volume":float(price["volume"]) if valid_price else None,"price_close_at":int(price["priceTime"]) if valid_price else None,
            "price_open_at":int(price["priceOpenTime"]) if valid_price else None,
            "bar_minutes":(price["priceTime"]-price["priceOpenTime"])/60000 if valid_price else None,
            "post_volume":n,"score_sum":sum(scores),"positive":sum(x>0 for x in scores),"negative":sum(x<0 for x in scores),
            "sentiment_index":row["sentiment"],"sentiment_momentum":row["momentum"],"volume_zscore":row["z"],
            "coverage_observed":coverage}
    atomic(path,encoded(all_rows))
