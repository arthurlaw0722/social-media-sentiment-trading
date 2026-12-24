from datetime import datetime, timedelta, timezone
import json
import os

import pytest
from pydantic import ValidationError
from live_contract import LiveSnapshot
from public_telemetry import PublicTelemetry, project
import cloud_live

NOW = datetime.now(timezone.utc).replace(minute=30,second=0,microsecond=0)
# Floor the fixture generation time to the actual current UTC time.
NOW = min(NOW,datetime.now(timezone.utc))
END = NOW.replace(minute=0,second=0,microsecond=0)
ASOF = datetime.now(timezone.utc)

def snapshot(asset="BTC"):
    times=[int((END-timedelta(hours=167-i)).timestamp()*1000) for i in range(168)]
    base=12345.678901
    rows=[dict(time=t,price=base*(1+i/1000) if i!=1 else None,
               priceTime=t if i!=1 else None, posts=4 if i==166 else 0,
               seen=None,excluded=None,flagged=None,scoreSum=None,
               sentiment=60 if i==166 else None,momentum=2.2 if i==166 else None,
               hourSentiment=60 if i==166 else None,hourVolume=4 if i==166 else 0,
               z=1.8 if i==166 else None,coverage_observed=True) for i,t in enumerate(times)]
    headlines=[]
    for i,(tag,eligible) in enumerate([("ETF",True),("ETF",True),("ETF",True),("FUD",True),("ETF",False),("private-text-should-not-leak",True)]):
        seen=END-timedelta(hours=1,minutes=20-i)
        headlines.append(dict(provider="finnhub_crypto",source="PRIVATE_SOURCE",title=f"PRIVATE_TITLE_{i}",
                              url=f"https://secret.invalid/{i}",published_at=seen-timedelta(minutes=1),seen_at=seen,
                              positive_votes=None,negative_votes=None,sentiment_index=60+i,
                              catalyst=tag,signal_eligible=eligible))
    status=dict(name="PRIVATE_PROVIDER",status="ok",last_attempt=ASOF,last_success=ASOF,retry_at=None,partial=0)
    crypto=asset in cloud_live.ASSETS[:5]
    return LiveSnapshot(schema_version="pulse.live.v2",asset=asset,market_regime="CRYPTO" if crypto else "US_EQUITIES",
        forecast_status="live_streaming",generated_at=ASOF,data_end=END,poll_interval_seconds=1800,
        price_forecast=None,forecast_note="private note",market_quote=dict(price=base,observed_at=ASOF,source="PRIVATE_SOURCE",unit="USDT" if crypto else "USD"),
        sources=dict(news=status,market=status,fear_greed=None),fear_greed=None,
        features=dict(sentiment_index=60,sentiment_momentum=2.2,volume_zscore=1.8,covered_hours_7d=168),
        rows=rows,non_regular_bands=[],market_session=None,headlines=headlines,
        stats=dict(clean_posts=6,signal_posts=4,raw_seen=10,filtered_or_duplicate=4))

def test_default_is_only_workflow_heartbeat():
    actual=project(snapshot()).model_dump(mode="json")
    assert actual["visibility"]=="status_only" and actual["metrics"] is None
    assert set(actual)=={"schema_version","asset","generated_at","poll_interval_seconds","pipeline_status","visibility","metrics"}

def test_derived_payload_contains_no_private_material():
    value=project(snapshot(),public_derived_authorized=True)
    m=value.metrics
    assert m.rows[0].price_index==100 and m.rows[1].price_index is None and m.rows[2].price_index==100.2
    assert m.price_index_base_at==m.rows[0].time
    assert m.filtered_ratio==.4
    assert m.upside_probability_1h is None and m.upside_probability_4h is None
    assert len(m.catalysts)==1 and m.catalysts[0].tag=="ETF" and m.catalysts[0].count==3
    assert m.catalysts[0].sentiment_index==61 and m.catalysts[0].time==m.rows[-2].time
    text=value.model_dump_json()
    for forbidden in ["PRIVATE_", "secret.invalid","12345.678901","private note","private-text-should-not-leak",'"headlines"','"market_quote"','"source"','"price"']:
        assert forbidden not in text

def test_fail_closed_schema():
    record=project(snapshot()).model_dump(mode="json")
    with pytest.raises(ValidationError):PublicTelemetry.model_validate({**record,"visibility":"derived"})
    with pytest.raises(ValidationError):PublicTelemetry.model_validate({**record,"title":"secret"})
    record=project(snapshot(),public_derived_authorized=True).model_dump(mode="json")
    record["metrics"]["rows"][0]["price"]=12345
    with pytest.raises(ValidationError):PublicTelemetry.model_validate(record)

@pytest.mark.parametrize("authorized",[False,True])
def test_all_ten_artifacts_are_separate(tmp_path,authorized):
    source=tmp_path/"source";source.mkdir()
    key=os.urandom(32)
    for asset in cloud_live.ASSETS:
        (source/f"pulse_live_{asset}.json").write_text(snapshot(asset).model_dump_json())
    dest=tmp_path/"pages";cloud_live.publish(source,dest,key,public_derived_authorized=authorized)
    assert len(list(dest.glob("*.json")))==20
    for asset in cloud_live.ASSETS:
        private=json.loads((dest/f"pulse_live_{asset}.json").read_text())
        public=PublicTelemetry.model_validate_json((dest/f"pulse_telemetry_{asset}.json").read_bytes())
        assert set(private)=={"schema_version","kind","encoding","nonce","ciphertext"}
        assert public.asset==asset and (public.metrics is not None)==authorized
        assert "PRIVATE_TITLE" not in json.dumps(private)
