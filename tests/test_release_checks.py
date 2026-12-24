import hashlib,json
import pytest
import release_checks as r

def test_pages_source_guard():
    r.validate_site_source({"build_type":"workflow"})
    with pytest.raises(ValueError): r.validate_site_source({"build_type":"legacy"})

def test_manifest_requires_all_assets_and_rejects_plaintext(tmp_path):
    for file in r.FILES:
        p=tmp_path/file;p.parent.mkdir(parents=True,exist_ok=True)
        if file.endswith(".html"):p.write_text("html")
        else:
            asset=file.rsplit("_",1)[-1].removesuffix(".json")
            d={"schema_version":"pulse.live.sealed.v1","kind":asset,"encoding":"gzip","nonce":"fixture","ciphertext":"fixture"} if "pulse_live_" in file else {"schema_version":"pulse.telemetry.open.v1","asset":asset}
            p.write_text(json.dumps(d))
    assets=tmp_path/"dashboard-assets";assets.mkdir();(assets/"index.js").write_text("fixture")
    result=r.manifest(tmp_path)
    assert len(result)==23 and result["index.html"]==hashlib.sha256(b"html").hexdigest()
    p=tmp_path/"data/pulse_live_BTC.json";p.write_text('{"title":"private"}')
    with pytest.raises(ValueError):r.manifest(tmp_path)
    p.unlink()
    with pytest.raises(FileNotFoundError):r.manifest(tmp_path)

def test_verify_detects_missing_and_mismatched_release(monkeypatch):
    import io
    payloads={}
    for file in r.FILES:
        asset=file.rsplit("_",1)[-1].removesuffix(".json")
        d={"schema_version":"pulse.live.sealed.v1","kind":asset,"encoding":"gzip","nonce":"fixture","ciphertext":"fixture"} if "pulse_live_" in file else {"schema_version":"pulse.telemetry.open.v1","asset":asset}
        payloads[file]=json.dumps(d).encode() if file.endswith(".json") else b"html"
    expected={file:r.digest(raw) for file,raw in payloads.items()}
    def fetch(req,timeout):
        path=req.full_url.split("example.test/",1)[-1].split("?",1)[0]
        return io.BytesIO(payloads[path])
    monkeypatch.setattr(r,"urlopen",fetch)
    monkeypatch.setattr(r.time,"sleep",lambda _:None)
    r.verify("https://example.test/",expected,attempts=1)
    payloads["index.html"]=b"old version"
    del payloads["data/pulse_live_BTC.json"]
    with pytest.raises(RuntimeError,match="pulse_live_BTC"):
        r.verify("https://example.test/",expected,attempts=1)
