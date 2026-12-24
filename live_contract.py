"""Separate validated wire contract for live research; frozen pulse.quant.v1 stays unchanged."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)

class SourceStatus(Strict):
    name:str
    status:str
    last_attempt:datetime|None
    last_success:datetime|None
    retry_at:datetime|None
    partial:int
    cadence_seconds:int|None=None
    latency:str|None=None
    contributors:list[str]=Field(default_factory=list)

class Sources(Strict):
    news:SourceStatus
    market:SourceStatus
    fear_greed:SourceStatus|None

class Quote(Strict):
    price:float=Field(gt=0)
    observed_at:datetime
    source:str
    unit:Literal["USDT","USD"]

class FearGreed(Strict):
    value:int=Field(ge=0,le=100)
    classification:str
    as_of:datetime
    source:Literal["Alternative.me"]
    scope:str
    url:Literal["https://alternative.me/crypto/fear-and-greed-index/"]

class Row(Strict):
    time:int
    price:float|None=Field(ge=0)
    priceTime:int|None
    posts:int=Field(ge=0)
    seen:None
    excluded:None
    flagged:None
    scoreSum:None
    sentiment:float|None=Field(ge=0,le=100)
    momentum:float|None
    hourSentiment:float|None=Field(ge=0,le=100)
    hourVolume:int=Field(ge=0)
    z:float|None
    coverage_observed:bool

class Headline(Strict):
    provider:Literal["cryptopanic","finnhub","finnhub_crypto","coindesk_rss","cointelegraph_rss"]
    source:str
    title:str
    url:str|None
    published_at:datetime
    seen_at:datetime
    positive_votes:int|None=Field(ge=0)
    negative_votes:int|None=Field(ge=0)
    sentiment_index:float=Field(ge=0,le=100)
    catalyst:str
    signal_eligible:bool

class Features(Strict):
    sentiment_index:float|None=Field(ge=0,le=100)
    sentiment_momentum:float|None
    volume_zscore:float|None
    covered_hours_7d:int=Field(ge=0,le=168)

class Stats(Strict):
    clean_posts:int=Field(ge=0)
    signal_posts:int=Field(ge=0)
    raw_seen:int=Field(ge=0)
    filtered_or_duplicate:int=Field(ge=0)

class SessionBand(Strict):
    start:int
    end:int

class LiveSnapshot(Strict):
    schema_version:Literal["pulse.live.v2"]
    asset:Literal["BTC","ETH","SOL","BNB","XRP","NVDA","TSLA","AAPL","MSFT","AMD"]
    market_regime:Literal["CRYPTO","US_EQUITIES"]
    forecast_status:Literal["live_streaming","live_degraded","live_stale"]
    generated_at:datetime
    data_end:datetime
    poll_interval_seconds:int=Field(default=300,ge=300)
    price_forecast:None
    forecast_note:str
    market_quote:Quote|None
    sources:Sources
    fear_greed:FearGreed|None
    features:Features
    rows:list[Row]=Field(min_length=168,max_length=168)
    non_regular_bands:list[SessionBand]
    market_session:Literal["REGULAR HOURS","AFTER-HOURS"]|None
    headlines:list[Headline]=Field(max_length=100)
    stats:Stats
    @model_validator(mode="after")
    def clocks(self):
        if self.data_end.tzinfo is None or self.generated_at.tzinfo is None or self.data_end>self.generated_at:
            raise ValueError("Invalid live snapshot clock")
        if self.rows[-1].time!=int(self.data_end.timestamp()*1000) or any(b.time-a.time!=3600000 for a,b in zip(self.rows,self.rows[1:])):
            raise ValueError("Invalid hourly grid")
        crypto=self.asset in {"BTC","ETH","SOL","BNB","XRP"}
        if crypto!=(self.market_regime=="CRYPTO") or (self.fear_greed is not None and not crypto):
            raise ValueError("Market regime mismatch")
        for r in self.rows:
            if r.priceTime is not None and r.priceTime>r.time:raise ValueError("Future close")
            if r.price is not None and r.priceTime is None:raise ValueError("Missing quote timestamp")
        if any(h.published_at.tzinfo is None or h.seen_at.tzinfo is None or h.published_at>h.seen_at or h.seen_at>self.generated_at for h in self.headlines):
            raise ValueError("Future headline")
        return self
