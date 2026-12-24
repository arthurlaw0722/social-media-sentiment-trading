"""Private, point-in-time live news and market ingestion. No order placement.

The live feed is deliberately separate from the frozen historical research
contract. Provider news is not the training tweet population; no live price
probability is claimed. Only completed hourly bars and first-seen information
enter the feature series. Raw headlines and market data stay local.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import numpy as np
import pandas as pd
from dotenv import load_dotenv

import nlp_pipeline as nlp
from backtest_engine import finite, iso, write_json
from api_server import catalyst
from live_contract import LiveSnapshot
from run_real_validation import PINNED_CLASSIFIER
from run_equity_validation import FINBERT_REVISION, expected_bars

LOG = logging.getLogger("pulse.live")
for _logger in ("httpx","httpcore"):logging.getLogger(_logger).setLevel(logging.CRITICAL)
HOUR = nlp.HOUR
FINN_CRYPTO_URL = "https://finnhub.io/api/v1/news"
RSS_FEEDS = {"coindesk_rss":"https://www.coindesk.com/arc/outboundfeeds/rss/",
             "cointelegraph_rss":"https://cointelegraph.com/rss"}
RSS_NAMES={"coindesk_rss":"CoinDesk","cointelegraph_rss":"Cointelegraph"}
FINN_URL = "https://finnhub.io/api/v1/company-news"
FNG_URL = "https://api.alternative.me/fng/"
RETENTION = pd.Timedelta(days=14)


class ProviderError(Exception):
    """Safe provider diagnostic; never embeds request URL, keys or bodies."""
    def __init__(self, status: str, retry_seconds=0):
        super().__init__(status)
        self.status = status
        self.retry_seconds = retry_seconds


@dataclass(frozen=True)
class Settings:
    finnhub: str | None
    authorized_rss: tuple[str,...] = ()

    @classmethod
    def load(cls, env_file):
        load_dotenv(env_file, override=False, interpolate=False)
        return cls(os.getenv("FINNHUB_API_KEY") or None, tuple(p for p in RSS_FEEDS if p in os.getenv("RSS_PROCESSING_AUTHORIZED","").split(",")))


def get_json(client, url, *, params=None, headers=None, attempts=3):
    """Bound request time; retry on transient network/server errors only.

    Auth/rate-limit errors stop immediately; caller persists cooldown.
    Never log request URLs (CryptoPanic authenticates in query).
    """
    for attempt in range(attempts):
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.RequestError:
            if attempt == attempts-1:
                raise ProviderError("network_error") from None
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (401, 403):
            raise ProviderError("unauthorized_or_plan_restricted", 3600)
        if response.status_code == 429:
            value = response.headers.get("Retry-After", "")
            retry = int(value) if value.isdigit() else 900
            raise ProviderError("rate_limited", max(900, retry))
        if response.status_code >= 500 and attempt < attempts-1:
            time.sleep(2 ** attempt)
            continue
        if response.status_code != 200:
            raise ProviderError(f"http_{response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise ProviderError("invalid_response") from None
    raise ProviderError("provider_unavailable")


def safe_url(value):
    try:
        raw = str(value or "").strip()
        parts = urlsplit(raw)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
            return None
        from urllib.parse import parse_qsl, urlencode
        query=urlencode([(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k.casefold() not in {"auth_token","api_key","apikey","token","access_token","signature"}])
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, query, ""))
    except ValueError:
        return None


def text_hash(value):
    clean = unicodedata.normalize("NFKC", value).casefold()
    clean = re.sub(r"[^\w]+", " ", clean).strip()
    return hashlib.sha256(clean.encode()).hexdigest()


def url_hash(url):
    if not url:
        return None
    parts = urlsplit(url)
    # Strip tracking but retain identity-bearing query parameters.
    from urllib.parse import parse_qsl, urlencode
    query = urlencode(sorted((k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True)
                             if not k.lower().startswith("utm_") and k.lower() not in {"fbclid","gclid"}))
    canonical = urlunsplit((parts.scheme,parts.netloc,parts.path.rstrip("/"),query,""))
    return hashlib.sha256(canonical.encode()).hexdigest()


def timestamp(value):
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            return pd.to_datetime(int(value), unit="s", utc=True)
        return pd.to_datetime(value, utc=True, errors="raise")
    except (ValueError, TypeError, OverflowError):
        return pd.NaT


def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def normalize_post(row, provider, asset, now):
    title = row.get("headline",row.get("title"))
    when = timestamp(row.get("datetime",row.get("published_at")))
    if not isinstance(title, str) or not title.strip() or pd.isna(when) or when > now or when < now - RETENTION:
        return None
    title = " ".join(title.strip().split())[:1000]
    source = row.get("source")
    if isinstance(source, dict): source = source.get("title") or source.get("domain")
    url = safe_url(row.get("original_url") or row.get("url"))
    votes = row.get("votes") if isinstance(row.get("votes"), dict) else {}
    return {"asset":asset,"provider":provider,"source":str(source or provider)[:100],
            "title":title,"url":url,"url_hash":url_hash(url),"text_hash":text_hash(title),
            "published_at":iso(when),"seen_at":iso(now),"positive_votes":count(votes.get("positive")),
            "negative_votes":count(votes.get("negative"))}


CRYPTO_ALIASES = {
    "BTC": ("Bitcoin",),
    "ETH": ("Ethereum","Ether"),
    "SOL": ("Solana",),
    "BNB": ("BNB Chain","Binance Coin","BNB Smart Chain"),
    "XRP": ("Ripple",),
}

def crypto_matches(title, related, assets):
    """Word-boundary matches for ticker/name; never equate Binance the exchange to BNB."""
    title=str(title or "")
    tokens=set(re.findall(r"[A-Za-z0-9]+",str(related or "").upper()))
    matched=[]
    for asset in assets:
        ticker=bool(re.search(rf"(?<![\w])[$]?{asset}(?![\w])",title))
        aliases="|".join(re.escape(x) for x in CRYPTO_ALIASES[asset])
        named=bool(re.search(rf"(?<![\w])(?:{aliases})(?![\w])",title,re.I))
        if asset in tokens or ticker or named: matched.append(asset)
    return matched

def route_crypto(rows, provider, assets, now):
    out={a:[] for a in assets}
    for row in rows:
        if not isinstance(row,dict): continue
        for a in crypto_matches(row.get("headline",row.get("title")),row.get("related"),assets):
            item=normalize_post(row,provider,a,now)
            if item:out[a].append(item)
    return out

def crypto_posts(client,key,assets,now):
    """Finnhub Market News: one request per cycle, not five ticker requests."""
    response=get_json(client,FINN_CRYPTO_URL,params={"category":"crypto"},
                      headers={"X-Finnhub-Token":key})
    if not isinstance(response,list):raise ProviderError("invalid_response")
    return route_crypto(response,"finnhub_crypto",assets,now)

def rss_posts(client,provider,assets,now):
    """Parse only an official publisher RSS feed; no HTML scraping or full text."""
    from defusedxml import ElementTree as ET
    from email.utils import parsedate_to_datetime
    try:
        with client.stream("GET",RSS_FEEDS[provider],headers={"Accept":"application/rss+xml, application/xml, text/xml"}) as r:
            if r.status_code==429:raise ProviderError("rate_limited",900)
            if r.status_code!=200:raise ProviderError(f"http_{r.status_code}",900)
            body=bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body)>2_000_000:raise ProviderError("response_too_large")
        document=ET.fromstring(bytes(body))
        items=document.findall("./channel/item")
        if document.tag.lower().split("}")[-1]!="rss" or document.find("./channel") is None:
            raise ProviderError("invalid_rss")
        rows=[]
        for item in items[:250]:
            try:when=parsedate_to_datetime(item.findtext("pubDate") or "")
            except (ValueError,TypeError,OverflowError):continue
            if when.tzinfo is None:continue
            rows.append({"headline":item.findtext("title"),"datetime":when.isoformat(),
                         "url":item.findtext("link"),"source":RSS_NAMES[provider]})
        return route_crypto(rows,provider,assets,now)
    except ProviderError:raise
    except Exception:raise ProviderError("rss_unavailable",900) from None


def equity_posts(client, key, asset, now):
    # Finnhub official free company-news endpoint. The separate news-sentiment
    # endpoint is not assumed available; FinBERT scores returned headlines.
    response = get_json(client, FINN_URL, params={"symbol":asset,"from":(now-pd.Timedelta(days=1)).date().isoformat(),
                 "to":now.date().isoformat()},headers={"X-Finnhub-Token":key})
    if not isinstance(response,list): raise ProviderError("invalid_response")
    return [item for row in response if isinstance(row,dict)
            if (item:=normalize_post(row,"finnhub",asset,now))], False


def fear_greed(client, now):
    raw = get_json(client, FNG_URL, params={"limit":1})
    try:
        item=raw["data"][0]; value=int(item["value"]); date=timestamp(item["timestamp"])
        if not 0<=value<=100 or pd.isna(date) or date>now: raise ValueError()
        return {"value":value,"classification":str(item["value_classification"]),"as_of":iso(date),
                "source":"Alternative.me","scope":"Bitcoin market, daily context",
                "url":"https://alternative.me/crypto/fear-and-greed-index/"}
    except (KeyError,ValueError,TypeError,IndexError):
        raise ProviderError("invalid_response") from None


class State:
    def __init__(self, root):
        root.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(root/"live_state.sqlite3", timeout=30)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS item (
          asset TEXT, provider TEXT, source TEXT, title TEXT, url TEXT, url_hash TEXT, text_hash TEXT,
          published_at TEXT, seen_at TEXT, score REAL, positive_votes INTEGER, negative_votes INTEGER,
          eligible INTEGER, PRIMARY KEY(asset,text_hash));
        CREATE UNIQUE INDEX IF NOT EXISTS item_url ON item(asset,url_hash) WHERE url_hash IS NOT NULL;
        CREATE TABLE IF NOT EXISTS poll (
          asset TEXT, time TEXT, status TEXT, raw INTEGER, rejected INTEGER, PRIMARY KEY(asset,time));
        CREATE TABLE IF NOT EXISTS provider (
          name TEXT PRIMARY KEY, last_attempt TEXT, last_success TEXT, status TEXT, retry_at TEXT, partial INTEGER);
        CREATE TABLE IF NOT EXISTS quota (provider TEXT, month TEXT, n INTEGER, PRIMARY KEY(provider,month));
        """)
    def close(self): self.db.close()
    def get_provider(self,name):
        r=self.db.execute("SELECT * FROM provider WHERE name=?",(name,)).fetchone()
        return dict(r) if r else {"name":name,"last_attempt":None,"last_success":None,"status":"not_started","retry_at":None,"partial":0}
    def record_provider(self,name,now,status,partial=False,retry=0):
        prev=self.get_provider(name)
        success=iso(now) if status=="ok" else prev["last_success"]
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO provider VALUES(?,?,?,?,?,?)",(name,iso(now),success,status,
                            iso(now+pd.Timedelta(seconds=retry)) if retry else None,int(partial)))
    def budget(self,provider,now,limit):
        month=now.strftime("%Y-%m")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            r=self.db.execute("SELECT n FROM quota WHERE provider=? AND month=?",(provider,month)).fetchone()
            used=r[0] if r else 0
            if used>=limit: return False
            self.db.execute("INSERT OR REPLACE INTO quota VALUES(?,?,?)",(provider,month,used+1))
        return True
    def record_poll(self,asset,now,status,raw=0,rejected=0):
        self.db.execute("INSERT OR REPLACE INTO poll VALUES(?,?,?,?,?)",(asset,iso(now),status,raw,rejected))
    def ingest(self,asset,items,now,predict):
        # Only newly seen headlines after successful warm-up are signal-eligible;
        # initial backfill is display-only, so no artificial burst of old news.
        previous=self.db.execute("SELECT MAX(time) FROM poll WHERE asset=? AND status='ok'",(asset,)).fetchone()[0]
        pending=[]; seen_text=set(); seen_url=set(); rejected=0
        with self.db:
            for item in items:
                if nlp.SPAM.search(item["title"]) or len(nlp.CASHTAG.findall(item["title"]))>3:
                    rejected+=1;continue
                row=self.db.execute("SELECT text_hash FROM item WHERE asset=? AND (text_hash=? OR url_hash=?)",
                        (asset,item["text_hash"],item["url_hash"])).fetchone()
                if row:
                    # Latest vote snapshot is displayed independently from historical NLP.
                    if item["positive_votes"] is not None or item["negative_votes"] is not None:
                        self.db.execute("UPDATE item SET positive_votes=COALESCE(?,positive_votes),negative_votes=COALESCE(?,negative_votes) WHERE asset=? AND text_hash=?",
                          (item["positive_votes"],item["negative_votes"],asset,row[0]))
                    rejected+=1;continue
                if item["text_hash"] in seen_text or (item["url_hash"] and item["url_hash"] in seen_url):
                    rejected+=1;continue
                pending.append(item);seen_text.add(item["text_hash"])
                if item["url_hash"]: seen_url.add(item["url_hash"])
            # Bounded classification batches, reusable model; provider retries never duplicate rows.
            for i in range(0,len(pending),32):
                group=pending[i:i+32]
                scores=np.asarray(predict(asset,[p["title"] for p in group]),dtype=float)
                if scores.shape!=(len(group),) or not np.isfinite(scores).all() or (np.abs(scores)>1.000001).any():
                    raise ProviderError("invalid_nlp_output")
                for p,score in zip(group,scores):
                    score=nlp.slang_override(p["title"],float(score),asset)
                    # First-seen clock is authoritative; don't backdate late stories.
                    eligible=int(previous is not None and pd.Timestamp(p["published_at"]) >= max(pd.Timestamp(previous)-pd.Timedelta(hours=1),now-pd.Timedelta(hours=2)))
                    self.db.execute("INSERT INTO item VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (asset,p["provider"],p["source"],p["title"],p["url"],p["url_hash"],p["text_hash"],
                         p["published_at"],p["seen_at"],score,p["positive_votes"],p["negative_votes"],eligible))
            self.record_poll(asset,now,"ok",len(items),rejected)
    def prune(self,now):
        cutoff=iso(now-RETENTION)
        with self.db:
            self.db.execute("DELETE FROM item WHERE seen_at<?",(cutoff,))
            self.db.execute("DELETE FROM poll WHERE time<?",(cutoff,))
            self.db.execute("DELETE FROM quota WHERE month<?",((now-pd.DateOffset(months=2)).strftime("%Y-%m"),))
    def items(self,asset):
        return [dict(r) for r in self.db.execute("SELECT * FROM item WHERE asset=? ORDER BY seen_at",(asset,))]
    def polls(self,asset):
        return [dict(r) for r in self.db.execute("SELECT * FROM poll WHERE asset=? ORDER BY time",(asset,))]


class Predictor:
    def __init__(self,device="auto"):
        self.device=device;self.cache={}
    def __call__(self,asset,texts):
        market=nlp.ASSETS[asset][0]
        if market not in self.cache:
            revision=PINNED_CLASSIFIER if asset in nlp.CRYPTO_ASSETS else FINBERT_REVISION
            self.cache[market]=nlp.load_sentiment_predictor(asset,self.device,revision)[0]
        return self.cache[market](texts)


def time_grid(asset,now):
    offset=pd.Timedelta(minutes=30 if asset in nlp.EQUITY_ASSETS else 0)
    end=(now-offset).floor("h")+offset
    return end-336*HOUR,end,offset


def market_data(asset,now):
    start,end,offset=time_grid(asset,now)
    # Price bars are completed and exchange-clock aligned. No weekend filling.
    bars,source=nlp.fetch_prices(asset,start,end,"1h")
    if asset in nlp.CRYPTO_ASSETS:
        expected=pd.date_range(start+HOUR,end,freq="h")
        if not pd.DatetimeIndex(bars.price_close_at).equals(expected): raise ProviderError("market_bars_incomplete")
        import ccxt
        ex=ccxt.binance({"enableRateLimit":True,"timeout":12000,"requests_trust_env":True,
             "urls":{"api":{"public":"https://data-api.binance.vision/api/v3"}}})
        raw=ex.public_get_ticker_price({"symbol":f"{asset}USDT"})
        quote=float(raw["price"])
        if not math.isfinite(quote) or quote<=0:raise ProviderError("invalid_spot_quote")
        # Binance price endpoint is a spot snapshot without exchange timestamp.
        latest={"price":quote,"observed_at":iso(pd.Timestamp.now(tz="UTC")),"source":"Binance spot","unit":"USDT"}
    else:
        actual=pd.DatetimeIndex(bars.price_close_at)
        want=pd.DatetimeIndex([b for _,b in expected_bars(start,end)])
        # A free Yahoo bar may arrive late. Missing bars stay null and cannot
        # turn into a live price forecast; allow only when all observed bars
        # belong to actual exchange sessions.
        if not actual.isin(want).all():raise ProviderError("invalid_exchange_bars")
        if len(want) and (want[-1]-actual[-1])>HOUR: raise ProviderError("market_bars_stale")
        latest={"price":float(bars.close.iloc[-1]),"observed_at":iso(bars.price_close_at.iloc[-1]),
                "source":"Yahoo Finance 1h completed bar","unit":"USD"}
    rows={}
    for b in bars.itertuples():
        t=(b.price_close_at-offset).ceil("h")+offset
        if t<=end:rows[iso(t)]={"price":float(b.close),"priceTime":int(b.price_close_at.timestamp()*1000),
                           "priceOpenTime":int(b.price_open_at.timestamp()*1000),"volume":float(b.volume) if hasattr(b,"volume") else None}
    return rows,latest,source


def make_snapshot(asset,now,items,polls,prices,quote,source_status,fng,poll_interval=300):
    start,end,offset=time_grid(asset,now)
    index=pd.date_range(start+HOUR,end,freq="h")
    frame=pd.DataFrame(index=index)
    frame["post_volume"]=0
    frame["score"]=np.nan
    eligible=[p for p in items if p["eligible"]]
    if eligible:
        e=pd.DataFrame(eligible)
        t=(pd.to_datetime(e.seen_at,utc=True)-offset).dt.floor("h")+offset+HOUR
        e["bucket"]=t
        group=e.groupby("bucket").score.agg(["size","mean"])
        frame["post_volume"]=group["size"].reindex(index).fillna(0).astype(int)
        frame["score"]=50*(1+group["mean"].reindex(index))
    # A successful poll in an hour is only an observed sample, not proof of
    # complete coverage. Missing polls explicitly invalidate the volume baseline.
    good=[pd.Timestamp(p["time"]) for p in polls if p["status"]=="ok"]
    bad=[pd.Timestamp(p["time"]) for p in polls if p["status"]!="ok"]
    known=set()
    # An hour is sampled only when successful polls span its boundaries with
    # no gap >20 minutes or failed poll. For delayed/low-quota sources this
    # intentionally leaves the 168-hour Z-score unavailable.
    tolerance=pd.Timedelta(seconds=max(900,poll_interval))
    max_gap=pd.Timedelta(seconds=max(1200, int(poll_interval*1.5)))
    good=pd.DatetimeIndex(good)
    if len(good):
        for bucket in index:
            lower=bucket-HOUR
            l=good.searchsorted(lower,side="left"); r=good.searchsorted(bucket,side="right")
            left=max(0,l-1);right=min(len(good),r+1)
            segment=good[left:right]
            if (len(segment)>=2 and segment[0]<=lower+tolerance
                and segment[0]>=lower-max_gap
                and segment[-1]>=bucket-tolerance
                and segment[-1]<=bucket+max_gap
                and (segment[1:]-segment[:-1]).max()<=max_gap
                and not any(lower<=x<bucket for x in bad)):
                known.add(bucket)
    frame["covered"]=frame.index.isin(known)
    history=frame.post_volume.where(frame.covered).shift(1).rolling(168,min_periods=168)
    sd=history.std(ddof=1)
    z=((frame.post_volume-history.mean())/sd.where(sd>0)).where(frame.covered)
    slow=frame.score.ewm(span=24,adjust=False,ignore_na=False).mean().where(frame.score.notna())
    momentum=frame.score-slow
    rows=[]
    for t,r in frame.tail(168).iterrows():
        price=prices.get(iso(t),{})
        rows.append({"time":int(t.timestamp()*1000),"price":price.get("price"),"priceTime":price.get("priceTime"),
          "posts":int(r.post_volume),"seen":None,"excluded":None,"flagged":None,"scoreSum":None,
          "sentiment":finite(r.score),"momentum":finite(momentum.loc[t]),"hourSentiment":finite(r.score),
          "hourVolume":int(r.post_volume),"z":finite(z.loc[t]),"coverage_observed":bool(r.covered)})
    posts=[]
    for p in reversed(items[-100:]):
        posts.append({k:p[k] for k in ("provider","source","title","url","published_at","seen_at","positive_votes","negative_votes")}|
            {"sentiment_index":50*(1+p["score"]),"catalyst":catalyst(p["title"],asset),"signal_eligible":bool(p["eligible"])})
    bands=[];session=None
    if asset in nlp.EQUITY_ASSETS:
        import exchange_calendars as xcals
        cal=xcals.get_calendar("XNYS")
        window_start=end-168*HOUR;cursor=window_start;regular=False
        for day in cal.sessions_in_range(pd.Timestamp(window_start.tz_convert("America/New_York").date()),
                                         pd.Timestamp(now.tz_convert("America/New_York").date())):
            a,b=cal.session_open(day),cal.session_close(day); regular|=a<=now<b
            x,y=max(window_start,a),min(end,b)
            if x<y:
                if cursor<x:bands.append({"start":int(cursor.timestamp()*1000),"end":int(x.timestamp()*1000)})
                cursor=max(cursor,y)
        if cursor<end:bands.append({"start":int(cursor.timestamp()*1000),"end":int(end.timestamp()*1000)})
        session="REGULAR HOURS" if regular else "AFTER-HOURS"
    last=frame.iloc[-1]
    news=source_status["news"]; market=source_status["market"]
    # The badge means active acquisition, NOT validation of a price predictor.
    fresh_news=news["status"]=="ok" and news.get("last_success") and now-pd.Timestamp(news["last_success"])<=pd.Timedelta(seconds=max(1200,int(poll_interval*2.5)))
    active=market["status"]=="ok" and bool(fresh_news) and quote is not None
    return {"schema_version":"pulse.live.v2","asset":asset,"market_regime":nlp.ASSETS[asset][0],
       "forecast_status":"live_streaming" if active else "live_degraded","generated_at":iso(now),"data_end":iso(end),
       "poll_interval_seconds":poll_interval,"price_forecast":None,"forecast_note":"Live news NLP is unvalidated for price prediction; frozen historical research remains separate.",
       "market_quote":quote,"sources":source_status,"fear_greed":fng if asset in nlp.CRYPTO_ASSETS else None,
       "features":{"sentiment_index":finite(last.score),"sentiment_momentum":finite(momentum.iloc[-1]),"volume_zscore":finite(z.iloc[-1]),
                   "covered_hours_7d":int(frame.covered.tail(168).sum())},
       "rows":rows,"non_regular_bands":bands,"market_session":session,"headlines":posts,"stats":{"clean_posts":len(items),"signal_posts":len(eligible),
         "raw_seen":sum(p["raw"] for p in polls),"filtered_or_duplicate":sum(p["rejected"] for p in polls)}}


def cycle(assets,root,state,settings,client,predict,*,market_fetch=market_data,now=None,poll_interval=300):
    fixed=now is not None
    now=now or pd.Timestamp.now(tz="UTC")
    def observed(): return now if fixed else pd.Timestamp.now(tz="UTC")
    state.prune(now)
    crypto=tuple(a for a in assets if a in nlp.CRYPTO_ASSETS)
    equities=tuple(a for a in assets if a in nlp.EQUITY_ASSETS)
    statuses={}
    def due(name,seconds):
        p=state.get_provider(name)
        return (not p["retry_at"] or now>=pd.Timestamp(p["retry_at"])) and (not p["last_attempt"] or now-pd.Timestamp(p["last_attempt"])>=pd.Timedelta(seconds=seconds))
    def error_status(e):
        return e.status if isinstance(e,ProviderError) else "provider_or_inference_error"
    if crypto:
        primary="finnhub_crypto"
        primary_ok=False;primary_attempted=False
        collected={a:[] for a in crypto}
        if settings.finnhub and due(primary,240):
            primary_attempted=True
            try:
                collected=crypto_posts(client,settings.finnhub,crypto,now)
                state.record_provider(primary,observed(),"ok");primary_ok=True
            except Exception as e:
                state.record_provider(primary,observed(),error_status(e),retry=getattr(e,"retry_seconds",0))
        elif not settings.finnhub:
            state.record_provider(primary,now,"missing_key")
        # Supplement sparse wires as well as provider failures, once per RSS source.
        fallback_assets=tuple(a for a in crypto if not any(pd.Timestamp(i["published_at"])>=now-pd.Timedelta(hours=6) for i in collected[a]))
        fallback_ok=False;fallback_attempted=False
        used_sources=set()
        if fallback_assets:
            for provider in settings.authorized_rss:
                if provider not in RSS_FEEDS or not due(provider,240):continue
                fallback_attempted=True
                try:
                    data=rss_posts(client,provider,fallback_assets,now)
                    for a in fallback_assets:collected[a].extend(data[a])
                    state.record_provider(provider,observed(),"ok");fallback_ok=True
                    used_sources.add(provider)
                except Exception as e:
                    state.record_provider(provider,observed(),error_status(e),retry=getattr(e,"retry_seconds",0))
        for a in crypto:
            name="crypto_news:"+a
            # Live acquisition can have zero matched headlines; don't invent sentiment.
            ok=primary_ok or (a in fallback_assets and fallback_ok)
            if ok:
                try:
                    stamp=observed()
                    for post in collected[a]:post["seen_at"]=iso(stamp)
                    state.ingest(a,collected[a],stamp,predict)
                    state.record_provider(name,observed(),"ok",partial=not primary_ok)
                except Exception:
                    state.record_provider(name,observed(),"inference_error")
                    with state.db:state.record_poll(a,observed(),"inference_error")
            elif primary_attempted or fallback_attempted or state.get_provider(name)["status"]=="not_started":
                status=state.get_provider(primary)["status"]
                if not settings.finnhub and not fallback_ok:status="news_sources_unavailable"
                state.record_provider(name,now,status if status!="ok" else "poll_skipped")
                with state.db:state.record_poll(a,now,status if status!="ok" else "poll_skipped")
            status=state.get_provider(name).copy()
            status["cadence_seconds"]=poll_interval
            status["latency"]="Finnhub crypto news; RSS only where explicitly authorized; sampled, not a real-time SLA"
            status["contributors"]=(["finnhub_crypto"] if primary_ok else [])+sorted(used_sources if a in fallback_assets else set())
            statuses[a]=status
    for a in equities:
        name="finnhub:"+a
        if not settings.finnhub: state.record_provider(name,now,"missing_key")
        elif due(name,240):
            try:
                data,partial=equity_posts(client,settings.finnhub,a,now)
                stamp=observed()
                for p in data: p["seen_at"]=iso(stamp)
                state.ingest(a,data,stamp,predict)
                state.record_provider(name,observed(),"ok",partial)
            except Exception as e:
                state.record_provider(name,now,error_status(e),retry=getattr(e,"retry_seconds",0))
                with state.db: state.record_poll(a,now,error_status(e))
        statuses[a]=state.get_provider(name)
        statuses[a]["cadence_seconds"]=poll_interval
        statuses[a]["contributors"]=["finnhub"] if statuses[a]["status"]=="ok" else []
    # F&G is daily and cached; fallback explicitly retains prior observation.
    fng_path=root/"live_fear_greed.json";fng=None
    if crypto:
        if fng_path.exists():
            try:fng=json.loads(fng_path.read_text())
            except (OSError,ValueError):pass
        if due("fear_greed",3600):
            try:
                fng=fear_greed(client,now);write_json(fng,fng_path);state.record_provider("fear_greed",now,"ok")
            except Exception as e:state.record_provider("fear_greed",now,error_status(e),retry=getattr(e,"retry_seconds",0))
    failures=set()
    for a in assets:
        path=root/f"pulse_live_{a}.json";previous={}
        try:previous=json.loads(path.read_text())
        except (OSError,ValueError):pass
        try:
            current=state.get_provider("market:"+a)
            if current["retry_at"] and now<pd.Timestamp(current["retry_at"]): raise ProviderError("cooldown")
            prices,quote,market=market_fetch(a,observed())
            state.record_provider("market:"+a,observed(),"ok")
        except Exception as e:
            # Preserve last known quotes, not fake fresh ones.
            if getattr(e,"status",None)!="cooldown": state.record_provider("market:"+a,now,error_status(e),retry=900)
            failures.add(a)
            prices={iso(pd.to_datetime(r["time"],unit="ms",utc=True)):{"price":r["price"],"priceTime":r["priceTime"]} for r in previous.get("rows",[])}
            quote=previous.get("market_quote");market={}
        source_status={"news":statuses[a],"market":state.get_provider("market:"+a),"fear_greed":state.get_provider("fear_greed") if a in nlp.CRYPTO_ASSETS else None}
        try:
            snapshot=make_snapshot(a,observed(),state.items(a),state.polls(a),prices,quote,source_status,fng,poll_interval=poll_interval)
            LiveSnapshot.model_validate(snapshot)
            write_json(snapshot,path)
            try:
                from shadow_capture import capture
                capture(root,a,snapshot,prices,state.items(a),source_status["market"]["status"]=="ok")
            except Exception as exc:
                LOG.warning("Private shadow capture unavailable: %s",type(exc).__name__)
        except Exception:
            failures.add(a);LOG.error("%s snapshot invalid; preserved last valid output",a);continue
        LOG.info("%s %s | market=%s news=%s | observed items=%d",a,snapshot["forecast_status"],source_status["market"]["status"],source_status["news"]["status"],len(snapshot["headlines"]))
    return len(failures)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assets",nargs="+",default=["all"]);p.add_argument("--output-dir",type=Path,default=Path("data"))
    p.add_argument("--check-keys",action="store_true",help="Check news access without downloading NLP models or printing keys");p.add_argument("--env-file",type=Path,default=Path(".env"));p.add_argument("--device",choices=("auto","cpu","cuda","mps"),default="auto")
    p.add_argument("--quiet",action="store_true",help=" suppress collection counts in public CI logs");p.add_argument("--threads",type=int,default=4);mode=p.add_mutually_exclusive_group();mode.add_argument("--loop",action="store_true");mode.add_argument("--once",action="store_true");p.add_argument("--interval",type=int,default=300)
    args=p.parse_args(argv)
    if args.interval<300 or args.threads<1:p.error("interval must be >=300 seconds; threads positive")
    settings=Settings.load(args.env_file);assets=nlp.resolve_assets(args.assets)
    docs=Path(__file__).resolve().parent/"docs"
    destination=args.output_dir.resolve()
    if destination==docs or docs in destination.parents:p.error("Private live provider data cannot be written into the public website")
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    # Never allow httpx request logging to print CryptoPanic query token.
    for logger in ("httpx","httpcore","ccxt","yfinance"):logging.getLogger(logger).setLevel(logging.CRITICAL)
    if not args.check_keys:
        import torch
        torch.set_num_threads(args.threads)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    # Process-level lock; a cron and loop cannot mutate the same durable state.
    import fcntl
    with (args.output_dir/".live.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:p.error("Another live worker is running for this output directory")
        state=State(args.output_dir);predict=Predictor(args.device)
        try:
            with httpx.Client(timeout=httpx.Timeout(20,connect=8),follow_redirects=False) as client:
                if args.check_keys:
                    now=pd.Timestamp.now(tz="UTC");failed=0
                    try:
                        if not settings.finnhub:raise ProviderError("missing_key")
                        data=crypto_posts(client,settings.finnhub,tuple(nlp.CRYPTO_ASSETS),now)
                        print("Finnhub Crypto News: access OK; attributed items",sum(len(v) for v in data.values()))
                    except ProviderError as e:print("Finnhub Crypto News:",e.status);failed+=1
                    try:
                        if not settings.finnhub:raise ProviderError("missing_key")
                        data,_=equity_posts(client,settings.finnhub,"NVDA",now)
                        print("Finnhub: access OK; NVDA items",len(data))
                    except ProviderError as e:print("Finnhub:",e.status);failed+=1
                    return int(failed>0)
                while True:
                    began=time.monotonic()
                    try:errors=cycle(assets,args.output_dir,state,settings,client,predict,poll_interval=args.interval)
                    except Exception:
                        LOG.error("Refresh failed; preserved previous atomic snapshots")
                        errors=len(assets)
                    if not args.loop:return int(errors==len(assets))
                    time.sleep(max(1,args.interval-(time.monotonic()-began)))
        except KeyboardInterrupt:return 0
        finally:state.close()


if __name__=="__main__":raise SystemExit(main())
