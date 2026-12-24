"""Fail-closed public projection of a private live snapshot.
Operational telemetry is always publishable. Provider-derived fields require
explicit rights for public display, even if raw text and USD quotes are removed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from statistics import mean
from typing import Literal

from pydantic import Field, model_validator
from live_contract import LiveSnapshot, Strict

VERSION = "pulse.telemetry.v1"
TAG_NAMES = (
    "Liquidations", "WhaleAlert", "Regulation", "ETF", "FUD", "HODL", "Breakout",
    "Staking", "Layer2", "DEX", "NetworkLoad", "RiskOn", "EarningsBeat",
    "Guidance", "ShortSqueeze", "FOMC", "AnalystUpgrade", "OptionsFlow",
    "Deliveries", "Margins", "DataCenter", "Unclassified"
)
Asset = Literal["BTC","ETH","SOL","BNB","XRP","NVDA","TSLA","AAPL","MSFT","AMD"]
Status = Literal["live_streaming","live_degraded","live_stale"]

class PublicRow(Strict):
    time: int
    price_index: float | None = Field(ge=0)
    sentiment_index: float | None = Field(ge=0,le=100)
    sentiment_momentum: float | None
    volume_zscore: float | None
    post_count: int = Field(ge=0)
    coverage_observed: bool

class PublicCatalyst(Strict):
    time: int
    tag: str
    sentiment_index: float = Field(ge=0,le=100)
    count: int = Field(ge=3)

class PublicMetrics(Strict):
    data_end: datetime
    price_index_base_at: int | None
    sentiment_index: float | None = Field(ge=0,le=100)
    sentiment_momentum: float | None
    volume_zscore: float | None
    filtered_ratio: float | None = Field(ge=0,le=1)
    # No validated live price forecasts exist yet. Never substitute
    # historical probabilities or the sentiment classifier's confidence.
    upside_probability_1h: None = None
    upside_probability_4h: None = None
    rows: list[PublicRow] = Field(min_length=168,max_length=168)
    catalysts: list[PublicCatalyst]
    non_regular_bands: list[tuple[int,int]]

    @model_validator(mode="after")
    def validate_grid(self):
        if self.data_end.tzinfo is None or self.rows[-1].time != int(self.data_end.timestamp()*1000):
            raise ValueError("Invalid telemetry end")
        if any(b.time-a.time != 3600000 for a,b in zip(self.rows,self.rows[1:])):
            raise ValueError("Invalid telemetry hourly grid")
        times = {r.time for r in self.rows}
        if any(c.time not in times or c.tag not in TAG_NAMES for c in self.catalysts):
            raise ValueError("Invalid catalyst aggregate")
        if len({(c.time,c.tag) for c in self.catalysts}) != len(self.catalysts):
            raise ValueError("Duplicate catalyst aggregate")
        indexed = [r for r in self.rows if r.price_index is not None]
        if indexed and (indexed[0].price_index != 100 or indexed[0].time != self.price_index_base_at):
            raise ValueError("Invalid index base")
        if not indexed and self.price_index_base_at is not None:
            raise ValueError("Invalid absent index base")
        return self

class PublicTelemetry(Strict):
    schema_version: Literal["pulse.telemetry.v1"] = VERSION
    asset: Asset
    generated_at: datetime
    poll_interval_seconds: int = Field(ge=300)
    pipeline_status: Status
    visibility: Literal["status_only","derived"]
    metrics: PublicMetrics | None

    @model_validator(mode="after")
    def validate_visibility(self):
        if self.generated_at.tzinfo is None:
            raise ValueError("Timezone required")
        if (self.metrics is None) != (self.visibility == "status_only"):
            raise ValueError("Telemetry visibility mismatch")
        if self.metrics and self.metrics.data_end > self.generated_at:
            raise ValueError("Future telemetry")
        return self

def rounded(x, digits=2):
    return None if x is None else round(x,digits)

def project(snapshot: LiveSnapshot, *, public_derived_authorized: bool = False) -> PublicTelemetry:
    common = dict(asset=snapshot.asset, generated_at=snapshot.generated_at,
                  poll_interval_seconds=snapshot.poll_interval_seconds,
                  pipeline_status=snapshot.forecast_status)
    if not public_derived_authorized:
        return PublicTelemetry(**common, visibility="status_only", metrics=None)

    first = next((r for r in snapshot.rows if r.price is not None and r.price > 0),None)
    rows = [
        PublicRow(time=r.time, price_index=rounded(100*r.price/first.price) if first and r.price is not None else None,
                  sentiment_index=rounded(r.sentiment),sentiment_momentum=rounded(r.momentum),
                  volume_zscore=rounded(r.z),post_count=r.posts,coverage_observed=r.coverage_observed)
        for r in snapshot.rows
    ]
    # Aggregate only eligible posts into their completed first-seen hour.
    # Never publish individual headline scores, timestamps, names, URLs or text.
    # The snapshot retains at most 100 headline records: catalysts are explicitly
    # a sample, not the full corpus. Suppress groups with fewer than 3 items.
    groups = defaultdict(list)
    end_ms = rows[-1].time
    first_ms = rows[0].time
    for h in snapshot.headlines:
        if not h.signal_eligible or h.catalyst not in TAG_NAMES:
            continue
        seen = int(h.seen_at.timestamp()*1000)
        bucket = end_ms - ((end_ms-seen)//3600000)*3600000
        # An item exactly on the boundary belongs to the following hour.
        if (end_ms-seen)%3600000 == 0:
            bucket += 3600000
        if first_ms <= bucket <= end_ms:
            groups[(bucket,h.catalyst)].append(h.sentiment_index)
    catalysts = [PublicCatalyst(time=t,tag=tag,count=len(scores),sentiment_index=round(mean(scores),1))
                 for (t,tag),scores in sorted(groups.items()) if len(scores)>=3]
    f = snapshot.features
    raw = snapshot.stats.raw_seen
    metrics = PublicMetrics(data_end=snapshot.data_end,price_index_base_at=first.time if first else None,
                            sentiment_index=rounded(f.sentiment_index),sentiment_momentum=rounded(f.sentiment_momentum),
                            volume_zscore=rounded(f.volume_zscore),
                            filtered_ratio=rounded(snapshot.stats.filtered_or_duplicate/raw,4) if raw else None,
                            rows=rows,catalysts=catalysts,
                            non_regular_bands=[(b.start,b.end) for b in snapshot.non_regular_bands])
    return PublicTelemetry(**common,visibility="derived",metrics=metrics)


class OpenProvenance(Strict):
    """Fixed source identifiers; no URLs from individual articles or USD quotes."""
    news_source: Literal["GDELT DOC","GDELT GAL","GDELT unavailable"]
    news_status: Literal["ok","partial","unavailable"]
    news_as_of: datetime | None
    model: Literal["CryptoBERT","FinBERT"]
    sample_sentiment_index: float | None = Field(ge=0,le=100)
    sample_count: int = Field(ge=0)
    price_source: Literal["Alternative.me","Unavailable"]
    price_status: Literal["sampled","stale","unavailable","license_required"]
    latest_price_index: float | None = Field(gt=0)
    latest_price_observed_at: datetime | None
    price_anchor_at: datetime | None
    fear_greed: int | None = Field(ge=0,le=100)
    fear_greed_as_of: datetime | None

    @model_validator(mode="after")
    def validate_pairs(self):
        if (self.sample_sentiment_index is None) != (self.sample_count==0):
            raise ValueError("Invalid sample count")
        if (self.latest_price_index is None) != (self.latest_price_observed_at is None):
            raise ValueError("Invalid sampled price")
        if (self.latest_price_index is None) != (self.price_anchor_at is None):
            raise ValueError("Invalid price anchor")
        if (self.fear_greed is None) != (self.fear_greed_as_of is None):
            raise ValueError("Invalid F&G time")
        return self


class OpenTelemetry(PublicTelemetry):
    schema_version: Literal["pulse.telemetry.open.v1"] = "pulse.telemetry.open.v1"
    visibility: Literal["derived"] = "derived"
    metrics: PublicMetrics
    provenance: OpenProvenance

    @model_validator(mode="after")
    def open_sources_only(self):
        p=self.provenance
        crypto=self.asset in {"BTC","ETH","SOL","BNB","XRP"}
        if p.model!=("CryptoBERT" if crypto else "FinBERT"):
            raise ValueError("Model regime mismatch")
        for t in (p.news_as_of,p.latest_price_observed_at,p.price_anchor_at,p.fear_greed_as_of):
            if t is not None and (t.tzinfo is None or t>self.generated_at):
                raise ValueError("Invalid source clock")
        if not crypto and (p.price_source!="Unavailable" or p.price_status!="license_required" or
                           p.latest_price_index is not None or self.metrics.price_index_base_at is not None or p.fear_greed is not None):
            raise ValueError("Equity quote source not licensed for public display")
        if p.price_source=="Unavailable" and (p.latest_price_index is not None or self.metrics.price_index_base_at is not None):
            raise ValueError("Unavailable prices cannot carry an index")
        return self
