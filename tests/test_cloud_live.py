import gzip,json,os
from datetime import datetime,timezone
from pathlib import Path
from email.utils import format_datetime
import httpx
import pandas as pd
import numpy as np
import pytest
from cryptography.exceptions import InvalidTag
import live_ingestion as l
from live_contract import LiveSnapshot
import cloud_live as c

NOW=pd.Timestamp.now(tz="UTC").floor("min")

def rss_doc(title,url="https://news.example/item"):
    date=format_datetime((NOW-pd.Timedelta(minutes=5)).to_pydatetime())
    return f'<?xml version="1.0"?><rss version="2.0"><channel><item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate></item></channel></rss>'

def quote(asset,now):
    return {},{"price":100.0,"observed_at":l.iso(now),"source":"fixture","unit":"USDT" if asset in l.nlp.CRYPTO_ASSETS else "USD"},{}

def test_rss_routing_and_xml_safety():
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=rss_doc("Bitcoin, Ethereum and XRP rise")))) as client:
        x=l.rss_posts(client,"cointelegraph_rss",l.nlp.CRYPTO_ASSETS,NOW)
        assert [a for a,v in x.items() if v]==["BTC","ETH","XRP"]
        assert x["BTC"][0]["provider"]=="cointelegraph_rss" and x["BTC"][0]["positive_votes"] is None
    bad='<!DOCTYPE rss [<!ENTITY x "bad">]><rss><channel><item><title>&x;</title></item></channel></rss>'
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=bad))) as client:
        with pytest.raises(l.ProviderError):l.rss_posts(client,"coindesk_rss",l.nlp.CRYPTO_ASSETS,NOW)

def test_ten_assets_with_primary_and_fallback(tmp_path):
    def answer(req):
        if req.url.host=="finnhub.io" and req.url.path.endswith("/news"):
            assert req.url.params["category"]=="crypto"
            return httpx.Response(200,json=[{"headline":"BTC rises","datetime":int(NOW.timestamp()),"source":"Example","url":"https://news.example/btc"}])
        if req.url.host=="finnhub.io":
            return httpx.Response(200,json=[{"headline":"earnings beat","datetime":int(NOW.timestamp()),"source":"Example","url":"https://news.example/equity"}])
        if "coindesk.com" in req.url.host:return httpx.Response(200,text=rss_doc("Solana and BNB rally"))
        if "cointelegraph.com" in req.url.host:return httpx.Response(200,text=rss_doc("Ethereum and XRP rally","https://news.example/item2"))
        return httpx.Response(200,json={"data":[{"value":"45","timestamp":str(int(NOW.timestamp())),"value_classification":"Fear"}]})
    state=l.State(tmp_path)
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        assert l.cycle(tuple(c.ASSETS),tmp_path,state,l.Settings("test-token",tuple(l.RSS_FEEDS)),client,lambda a,t:np.full(len(t),.2),market_fetch=quote,now=NOW,poll_interval=1800)==0
    state.close()
    for a in c.ASSETS:
        snap=LiveSnapshot.model_validate_json((tmp_path/f"pulse_live_{a}.json").read_bytes())
        assert snap.forecast_status=="live_streaming" and snap.poll_interval_seconds==1800
        assert snap.headlines and snap.price_forecast is None
        assert snap.features.volume_zscore is None
    assert LiveSnapshot.model_validate_json((tmp_path/"pulse_live_BNB.json").read_bytes()).headlines[0].provider=="coindesk_rss"

def test_authenticated_encryption_and_tampering():
    key=os.urandom(32);message=gzip.compress(b'{"title":"private headline"}')
    first=c.seal(key,"BTC",message);second=c.seal(key,"BTC",message)
    assert first["nonce"]!=second["nonce"] and "private headline" not in json.dumps(first)
    assert c.unseal(key,"BTC",first)==message
    with pytest.raises(InvalidTag):c.unseal(os.urandom(32),"BTC",first)
    with pytest.raises(ValueError):c.unseal(key,"ETH",first)
    altered={**first,"ciphertext":c.b64(c.unb64(first["ciphertext"])[:-1]+bytes([c.unb64(first["ciphertext"])[-1]^1]))}
    with pytest.raises(InvalidTag):c.unseal(key,"BTC",altered)

def test_full_state_restore_and_seal_public(tmp_path):
    root=tmp_path/"private";root.mkdir();state=l.State(root)
    status={"name":"test","status":"ok","last_attempt":l.iso(NOW),"last_success":l.iso(NOW),"retry_at":None,"partial":0}
    for a in c.ASSETS:
        snapshot=l.make_snapshot(a,NOW,[],[],{},None,{"news":status,"market":status,"fear_greed":None},None,poll_interval=1800)
        l.write_json(snapshot,root/f"pulse_live_{a}.json")
    state.record_provider("test",NOW,"ok");state.close()
    key=os.urandom(32);sealed=tmp_path/"sealed-state.json";restored=tmp_path/"restored"
    c.save_state(root,sealed,key)
    assert b"live_state.sqlite3" not in sealed.read_bytes()
    assert c.restore_state(sealed,restored,key)
    for a in c.ASSETS: assert (restored/f"pulse_live_{a}.json").read_bytes()==(root/f"pulse_live_{a}.json").read_bytes()
    dest=tmp_path/"public";c.publish(restored,dest,key)
    for a in c.ASSETS:
        raw=json.loads((dest/f"pulse_live_{a}.json").read_text())
        assert "rows" not in raw and "headlines" not in raw
        decrypted=LiveSnapshot.model_validate_json(gzip.decompress(c.unseal(key,a,raw)))
        assert decrypted.asset==a

def test_no_partial_publication(tmp_path):
    with pytest.raises(FileNotFoundError):c.publish(tmp_path,tmp_path/"public",os.urandom(32))
    assert not (tmp_path/"public").exists()

def test_stale_fallback_reencrypts_without_refreshing_timestamp(tmp_path):
    from datetime import timedelta
    old=NOW-pd.Timedelta(hours=4)
    state=tmp_path/"prior";state.mkdir()
    status={"name":"test","status":"ok","last_attempt":l.iso(old),"last_success":l.iso(old),"retry_at":None,"partial":0}
    for asset in c.ASSETS:
        snap=l.make_snapshot(asset,old,[],[],{},None,{"news":status,"market":status,"fear_greed":None},None,poll_interval=1800)
        l.write_json(snap,state/f"pulse_live_{asset}.json")
    dest=tmp_path/"public";key=os.urandom(32)
    with pytest.raises(ValueError):c.publish(state,dest,key)
    assert not dest.exists()
    c.publish(state,dest,key,stale_fallback=True)
    for asset in c.ASSETS:
        obj=json.loads((dest/f"pulse_live_{asset}.json").read_text())
        snap=LiveSnapshot.model_validate_json(gzip.decompress(c.unseal(key,asset,obj)))
        assert snap.forecast_status=="live_stale" and snap.generated_at==old
