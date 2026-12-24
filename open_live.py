"""Independent public news telemetry: GDELT metadata + permitted Alternative.me.
Do not import or read the restricted private worker's state or credentials.
Only hashes, derived NLP scores, tags and licensed price samples are retained;
the optional cache is encrypted with domain-separated AES-GCM.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import io
import json
import math
import os
from pathlib import Path
import re
import time
import zipfile

import httpx
import numpy as np
import pandas as pd
from defusedxml import ElementTree
from langdetect import DetectorFactory, detect_langs, LangDetectException

from api_server import catalyst
from cloud_live import ASSETS, atomic, encoded, get_key, seal, unseal
from live_ingestion import Predictor, safe_url, text_hash, url_hash, time_grid, timestamp, fear_greed
from nlp_pipeline import SPAM, CASHTAG, slang_override, CRYPTO_ASSETS

DetectorFactory.seed = 0
HOUR_MS=3_600_000
DAY_MS=24*HOUR_MS
CADENCE=1800
DOC="https://api.gdeltproject.org/api/v2/doc/doc"
GAL="https://data.gdeltproject.org/gdeltv3/gal/feed.rss"
TICKER="https://api.alternative.me/v2/ticker/"
QUERY_CRYPTO='(bitcoin OR ethereum OR solana OR "BNB Chain" OR BNB OR XRP OR "Ripple Labs") sourcelang:english'
QUERY_EQUITY='(Nvidia OR NVDA OR Tesla OR TSLA OR "Apple Inc" OR AAPL OR Microsoft OR MSFT OR "Advanced Micro Devices" OR AMD) sourcelang:english'
STATE_KIND="open-state-v1"
SOURCE_NAMES={"GDELT DOC","GDELT GAL"}
from public_telemetry import OpenTelemetry, OpenProvenance, PublicMetrics, PublicRow, PublicCatalyst, TAG_NAMES

def ms(value):
    return int(pd.Timestamp(value).timestamp()*1000)
def utc(value):
    return datetime.fromtimestamp(value/1000,tz=timezone.utc)
def finite(x):
    return round(float(x),2) if x is not None and math.isfinite(float(x)) else None

def fetch_bytes(client,url,params=None,limit=8_000_000):
    with client.stream("GET",url,params=params,headers={"Accept":"application/json, application/rss+xml, application/xml","User-Agent":"MarketPulseResearch/1.0"},follow_redirects=False) as response:
        response.raise_for_status()
        result=bytearray()
        for block in response.iter_bytes():
            result.extend(block)
            if len(result)>limit:raise ValueError("Provider response too large")
    return bytes(result)

def english_title(title):
    try:
        langs=detect_langs(title)
        return bool(langs and langs[0].lang=="en" and langs[0].prob>=.7)
    except LangDetectException:return False

def matches(title,assets):
    """Conservative title-only routing; ambiguous Apple/Ripple/SOL need context."""
    hits=[]
    for a in assets:
        if a=="BTC": pattern=r"\b(?:Bitcoin|BTC)\b"
        elif a=="ETH": pattern=r"\bEthereum\b|(?<!\w)ETH(?!\w)"
        elif a=="SOL": pattern=r"\bSolana\b|(?<!\w)SOL(?!\w).{0,25}\b(?:crypto|token|price|coin|blockchain)\b"
        elif a=="BNB": pattern=r"\b(?:BNB|Binance Coin|BNB Smart Chain)\b"
        elif a=="XRP": pattern=r"\b(?:XRP|Ripple Labs)\b|\bRipple\b.{0,25}\b(?:crypto|token|blockchain|payment|SEC)\b"
        elif a=="NVDA": pattern=r"\b(?:Nvidia|NVDA)\b"
        elif a=="TSLA": pattern=r"\bTSLA\b|\bTesla\b"
        elif a=="AAPL": pattern=r"\b(?:AAPL|Apple Inc|iPhone|MacBook|iPad)\b|\bApple\b.{0,45}\b(?:stock|shares|earnings|CEO|App Store|iOS|AI|revenue|device|tech|market cap|antitrust|watch|sales)\b"
        elif a=="MSFT": pattern=r"\b(?:Microsoft|MSFT)\b"
        else:pattern=r"\b(?:AMD|Advanced Micro Devices)\b"
        if a=="TSLA" and re.search(r"\bNikola Tesla\b",title,re.I) and not re.search(r"\b(?:TSLA|shares|stock|EV|Musk)\b",title,re.I):
            continue
        if a=="AMD" and re.search(r"\b(?:macular degeneration|ophthalmology|retina)\b",title,re.I):continue
        if re.search(pattern,title,re.I):hits.append(a)
    return hits

def row(title,url,when,now,assets,check_language=False):
    if not isinstance(title,str) or not title.strip() or len(title)>1000:return []
    title=" ".join(title.split())
    clean_url=safe_url(url)
    t=timestamp(when)
    if not clean_url or pd.isna(t) or t>now or t<now-pd.Timedelta(hours=6):return []
    matched=matches(title,assets)
    if not matched or (check_language and not english_title(title)):return []
    return [(a,{"title":title,"hash":text_hash(title),"url_hash":url_hash(clean_url),"source_at":ms(t)}) for a in matched]

def doc_posts(client,query,assets,now):
    raw=json.loads(fetch_bytes(client,DOC,{"query":query,"mode":"artlist","format":"json","timespan":"6h","maxrecords":250,"sort":"datedesc"}))
    records=raw.get("articles")
    if not isinstance(records,list):raise ValueError("Invalid GDELT DOC response")
    out=defaultdict(list)
    for r in records[:250]:
        if not isinstance(r,dict) or str(r.get("language","English")).lower()!="english":continue
        t=pd.to_datetime(r.get("seendate"),format="%Y%m%dT%H%M%SZ",utc=True,errors="coerce")
        for asset,item in row(r.get("title"),r.get("url"),t,now,assets):out[asset].append(item)
    return out,len(records)>=250

def gal_posts(client,assets,now):
    root=ElementTree.fromstring(fetch_bytes(client,GAL),forbid_dtd=True,forbid_entities=True,forbid_external=True)
    out=defaultdict(list);newest=None
    items=root.findall("./channel/item")
    if root.tag!="rss" or not items:raise ValueError("Invalid GAL feed")
    for item in items:
        try:t=pd.Timestamp(parsedate_to_datetime(item.findtext("pubDate"))).tz_convert("UTC")
        except Exception:continue
        if now-pd.Timedelta(minutes=50)<=t<=now:newest=t if newest is None else max(t,newest)
        for asset,v in row(item.findtext("title"),item.findtext("link"),t,now,assets,check_language=True):out[asset].append(v)
    if newest is None:raise ValueError("Stale GAL feed")
    return out

def fetch_news(client,now,assets=ASSETS,pause=time.sleep):
    output={};fallback=[]
    groups=[(QUERY_CRYPTO,tuple(a for a in assets if a in CRYPTO_ASSETS)),(QUERY_EQUITY,tuple(a for a in assets if a not in CRYPTO_ASSETS))]
    for i,(query,group) in enumerate(groups):
        if not group:continue
        if i:pause(5.1)
        try:
            data,capped=doc_posts(client,query,group,now)
            for a in group:output[a]=("GDELT DOC","partial" if capped else "ok",data[a])
        except Exception:fallback.extend(group)
    if fallback:
        try:
            data=gal_posts(client,tuple(fallback),now)
            for a in fallback:output[a]=("GDELT GAL","partial",data[a])
        except Exception:
            for a in fallback:output[a]=("GDELT unavailable","unavailable",[])
    return output

def alternative_prices(client,now):
    data=json.loads(fetch_bytes(client,TICKER,{"limit":100,"structure":"array"}))
    rows=data.get("data")
    if not isinstance(rows,list):raise ValueError("Invalid Alternative.me ticker")
    names={"BTC":"bitcoin","ETH":"ethereum","SOL":"solana","BNB":"bnb","XRP":"xrp"}
    out={}
    for r in rows:
        try:
            a=r["symbol"]; name=r["name"].casefold()
            if a not in names or name not in {names[a],"binance coin" if a=="BNB" else names[a],"ripple" if a=="XRP" else names[a]}:continue
            price=float(r["quotes"]["USD"]["price"]);observed=timestamp(r["last_updated"])
            if pd.isna(observed) or observed>now or now-observed>pd.Timedelta(minutes=30) or price<=0 or not math.isfinite(price):continue
            out[a]={"observed_at":ms(observed),"seen_at":ms(now),"price":price}
        except (KeyError,TypeError,ValueError):continue
    return out

def blank_state():
    return {a:{"posts":[],"polls":[],"prices":[]} for a in ASSETS}

def load_state(path,key):
    if key is None or not path.exists():return blank_state()
    content=unseal(key,STATE_KIND,json.loads(path.read_bytes()))
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        if z.namelist()!=["open.json"] or z.getinfo("open.json").file_size>24_000_000:raise ValueError("Invalid open cache")
        data=json.loads(z.read("open.json"))
    if set(data)!=set(ASSETS):raise ValueError("Invalid open cache assets")
    for a,v in data.items():
        if set(v)!={"posts","polls","prices"}:raise ValueError("Invalid open cache shape")
        if any(set(p)!={"hash","url_hash","source_at","seen_at","score","tag","eligible"} for p in v["posts"]):
            raise ValueError("Unexpected data in public state")
        if any(set(p)!={"time","source","status","raw","rejected"} or p["source"] not in SOURCE_NAMES|{"GDELT unavailable"} for p in v["polls"]):
            raise ValueError("Unexpected source in public state")
        if any(set(p)!={"observed_at","seen_at","price"} for p in v["prices"]) or (a not in CRYPTO_ASSETS and v["prices"]):
            raise ValueError("Unexpected quote source in public state")
    return data

def save_state(data,path,key):
    if key is None:return
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:z.writestr("open.json",encoded(data))
    atomic(path,encoded(seal(key,STATE_KIND,buf.getvalue())))

def ingest(asset,state,news,now,predict):
    source,status,records=news
    stamp=ms(now);cut=stamp-14*DAY_MS
    for k,col in (("posts","seen_at"),("polls","time"),("prices","seen_at")):state[k]=[r for r in state[k] if r[col]>=cut]
    hashes={p["hash"] for p in state["posts"]};urls={p["url_hash"] for p in state["posts"]}
    previous=next((p["time"] for p in reversed(state["polls"]) if p["status"] in {"ok","partial"}),None)
    new=[];rejected=0
    for r in records:
        if r["hash"] in hashes or r["url_hash"] in urls or SPAM.search(r["title"]) or len(CASHTAG.findall(r["title"]))>3:
            rejected+=1;continue
        hashes.add(r["hash"]); urls.add(r["url_hash"]);new.append(r)
    if status!="unavailable":
        try:
            scored=[]
            for i in range(0,len(new),32):
                batch=new[i:i+32]
                scores=np.asarray(predict(asset,[r["title"] for r in batch]),dtype=float)
                if scores.shape!=(len(batch),) or not np.isfinite(scores).all() or (np.abs(scores)>1.000001).any():raise ValueError("Invalid model result")
                for r,score in zip(batch,scores):
                    score=float(slang_override(r["title"],float(score),asset))
                    tag=catalyst(r["title"],asset)
                    # Startup/backlog is a contemporaneous sample but not a historical signal.
                    eligible=previous is not None and r["source_at"]>=max(previous-HOUR_MS,stamp-2*HOUR_MS)
                    scored.append({k:r[k] for k in ("hash","url_hash","source_at")}|{"seen_at":stamp,"score":score,"tag":tag,"eligible":eligible})
            state["posts"].extend(scored)
        except Exception as e:
            print(asset,"NLP inference failed:",type(e).__name__)
            status="unavailable"
    state["polls"].append({"time":stamp,"source":source,"status":status,"raw":len(records),"rejected":rejected})
    # Bounded encrypted cache. Truncation invalidates coverage, never silently
    # changes the rolling volume baseline.
    if len(state["posts"])>6000:
        state["posts"]=state["posts"][-6000:]
        oldest=state["posts"][0]["seen_at"]
        for p in state["polls"]:
            if p["time"]<=oldest and p["status"]=="ok":p["status"]="partial"


def session_bands(asset,end,now):
    if asset in CRYPTO_ASSETS:return []
    import exchange_calendars as xcals
    cal=xcals.get_calendar("XNYS")
    window_start=end-168*HOUR_MS;cursor=pd.Timestamp(utc(window_start)); last=pd.Timestamp(utc(end));bands=[]
    for d in cal.sessions_in_range(pd.Timestamp(cursor.tz_convert("America/New_York").date()),pd.Timestamp(now.tz_convert("America/New_York").date())):
        a,b=max(cursor,cal.session_open(d)),min(last,cal.session_close(d))
        if a<b:
            if cursor<a:bands.append((ms(cursor),ms(a)))
            cursor=max(cursor,b)
    if cursor<last:bands.append((ms(cursor),end))
    return bands

def build(asset,state,now,fng):
    _,end_ts,_=time_grid(asset,now); end=ms(end_ts); stamp=ms(now)
    times=list(range(end-335*HOUR_MS,end+1,HOUR_MS)); rows=[]
    groups=defaultdict(list);tags=defaultdict(list)
    def bucket(t):return end-((end-t)//HOUR_MS)*HOUR_MS+(HOUR_MS if (end-t)%HOUR_MS==0 else 0)
    for p in state["posts"]:
        if p["eligible"]:
            t=bucket(p["seen_at"]);groups[t].append(p["score"])
            if p["tag"] in TAG_NAMES:tags[(t,p["tag"])].append(p["score"])
    # GAL is a 15-minute sample and capped DOC results are incomplete.
    # Only uncapped successful DOC polls can support 168h volume baseline.
    good=sorted(p["time"] for p in state["polls"] if p["status"]=="ok" and p["source"]=="GDELT DOC")
    bad=[p["time"] for p in state["polls"] if p["status"]!="ok" or p["source"]!="GDELT DOC"]
    import bisect
    covered=[]
    for t in times:
        lo=t-HOUR_MS;i=bisect.bisect_left(good,lo);j=bisect.bisect_right(good,t)
        segment=good[max(0,i-1):min(len(good),j+1)]
        covered.append(len(segment)>=2 and segment[0]>=lo-45*60_000 and segment[0]<=lo+30*60_000 and segment[-1]>=t-30*60_000 and segment[-1]<=t+45*60_000 and all(b-a<=45*60_000 for a,b in zip(segment,segment[1:])) and not any(lo<=x<t for x in bad))
    score=pd.Series([50*(1+np.mean(groups[t])) if groups[t] else np.nan for t in times])
    volume=pd.Series([len(groups[t]) for t in times])
    coverage=pd.Series(covered)
    slow=score.ewm(span=24,adjust=False,ignore_na=False).mean().where(score.notna())
    baseline=volume.where(coverage).shift(1).rolling(168,min_periods=168)
    sd=baseline.std(ddof=1)
    z=((volume-baseline.mean())/sd.where(sd>0)).where(coverage)
    price_by_bucket={}
    valid_prices=sorted((p for p in state["prices"] if stamp-7*DAY_MS<=p["seen_at"]<=stamp and p["observed_at"]<=p["seen_at"]),key=lambda p:p["seen_at"])
    for p in valid_prices:
        t=bucket(p["seen_at"])
        if t<=end:price_by_bucket[t]=p
    last_times=times[-168:]
    first=next((price_by_bucket[t] for t in last_times if t in price_by_bucket),None)
    anchor=first or (valid_prices[0] if valid_prices else None)
    for i,t in enumerate(times[-168:],start=168):
        r=price_by_bucket.get(t)
        rows.append(PublicRow(time=t,price_index=finite(100*r["price"]/first["price"]) if first and r else None,
                    sentiment_index=finite(score[i]),sentiment_momentum=finite(score[i]-slow[i]),volume_zscore=finite(z[i]),
                    post_count=int(volume[i]),coverage_observed=bool(coverage[i])))
    cats=[PublicCatalyst(time=t,tag=tag,sentiment_index=round(50*(1+float(np.mean(values))),1),count=len(values))
          for (t,tag),values in sorted(tags.items()) if len(values)>=3 and t in last_times]
    poll=state["polls"][-1]
    recent=[p for p in state["posts"] if stamp-6*HOUR_MS<=p["seen_at"]<=stamp and p["source_at"]>=stamp-6*HOUR_MS]
    last_success=next((p for p in reversed(state["polls"]) if p["status"] in {"ok","partial"}),None)
    raw=sum(p["raw"] for p in state["polls"]); rejected=sum(p["rejected"] for p in state["polls"])
    latest=valid_prices[-1] if valid_prices else None
    crypto=asset in CRYPTO_ASSETS
    news_ok=poll["status"]!="unavailable"
    price_fresh=bool(latest and stamp-latest["observed_at"]<=75*60_000)
    meta=OpenProvenance(news_source=poll["source"],news_status=poll["status"],news_as_of=utc(last_success["time"]) if last_success else None,
       model="CryptoBERT" if crypto else "FinBERT",sample_sentiment_index=finite(50*(1+np.mean([p["score"] for p in recent]))) if recent else None,sample_count=len(recent),
       price_source="Alternative.me" if crypto else "Unavailable",price_status=("sampled" if price_fresh else "stale" if latest else "unavailable") if crypto else "license_required",
       latest_price_index=finite(100*latest["price"]/anchor["price"]) if latest and anchor else None,latest_price_observed_at=utc(latest["observed_at"]) if latest else None,
       price_anchor_at=utc(anchor["observed_at"]) if anchor else None,fear_greed=fng["value"] if crypto and fng else None,
       fear_greed_as_of=pd.Timestamp(fng["as_of"]).to_pydatetime() if crypto and fng else None)
    metrics=PublicMetrics(data_end=utc(end),price_index_base_at=next((r.time for r in rows if r.price_index is not None),None),
       sentiment_index=finite(score.iloc[-1]),sentiment_momentum=finite(score.iloc[-1]-slow.iloc[-1]),volume_zscore=finite(z.iloc[-1]),filtered_ratio=round(rejected/raw,4) if raw else None,
       rows=rows,catalysts=cats,non_regular_bands=session_bands(asset,end,now))
    return OpenTelemetry(asset=asset,generated_at=now.to_pydatetime(),poll_interval_seconds=CADENCE,
          pipeline_status="live_streaming" if news_ok and (not crypto or price_fresh) else "live_degraded",metrics=metrics,provenance=meta)

def run(root,cache,key,client,predict,*,now=None,pause=time.sleep):
    static=now is not None; now=now or pd.Timestamp.now(tz="UTC")
    try:data=load_state(cache,key)
    except Exception as e:
        print("Open state unavailable; cold start:",type(e).__name__)
        data=blank_state()
    news=fetch_news(client,now,pause=pause)
    try:prices=alternative_prices(client,now)
    except Exception:prices={}
    try:fng=fear_greed(client,now)
    except Exception:fng=None
    records={}
    for a in ASSETS:
        stamp=now if static else pd.Timestamp.now(tz="UTC")
        state=data[a];ingest(a,state,news[a],stamp,predict)
        if a in prices and not any(p["observed_at"]==prices[a]["observed_at"] for p in state["prices"]):
            state["prices"].append(prices[a])
        records[a]=build(a,state,stamp,fng)
    save_state(data,cache,key)
    for a,r in records.items():
        atomic(root/f"pulse_telemetry_{a}.json",r.model_dump_json().encode())
        print(a,r.provenance.news_status,r.provenance.news_source,"sample",r.provenance.sample_count,"price",r.provenance.price_status)
    return records

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--destination",type=Path,required=True);p.add_argument("--cache",type=Path,required=True);args=p.parse_args()
    # Missing private vault credentials must not prevent open telemetry.
    try:key=get_key() if os.getenv("PULSE_LIVE_KEY") else None
    except ValueError:
        print("Open state key unavailable; running without persistent cache")
        key=None
    import torch
    torch.set_num_threads(2)
    with httpx.Client(timeout=httpx.Timeout(25,connect=8),follow_redirects=False) as client:
        run(args.destination,args.cache,key,client,Predictor("cpu"))

if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Open telemetry failed: "+type(e).__name__) from None
