"""Seal private live state + snapshots for personal access over static Pages.

The API key and decryption key are distinct, never put into artifacts/caches.
Only randomized authenticated ciphertext is published. No server holds a
public plaintext endpoint. The decrypted data stays inside the user's browser.
"""
from __future__ import annotations
import argparse
import base64
import gzip
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime,timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from live_contract import LiveSnapshot

ASSETS=("BTC","ETH","SOL","BNB","XRP","NVDA","TSLA","AAPL","MSFT","AMD")
VERSION="pulse.live.sealed.v1"
ALLOWED_STATE={"live_state.sqlite3","live_fear_greed.json","shadow_observations.json",*(f"pulse_live_{a}.json" for a in ASSETS)}
MAX_STATE=32_000_000


def get_key():
    raw=os.getenv("PULSE_LIVE_KEY","").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",raw):
        raise ValueError("PULSE_LIVE_KEY must be a 43-character URL-safe base64 random key (32 bytes)")
    key=base64.urlsafe_b64decode(raw+"=")
    if len(key)!=32 or base64.urlsafe_b64encode(key).decode().rstrip("=")!=raw:
        raise ValueError("PULSE_LIVE_KEY must encode exactly 32 bytes")
    return key


def b64(data):return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")
def unb64(data):return base64.b64decode(data+"="*(-len(data)%4),altchars=b"-_",validate=True)
def aad(kind):return (VERSION+":"+kind).encode("ascii")


def seal(key,kind,content):
    """96-bit random nonce per encryption, AES-256-GCM with domain-separated AAD."""
    nonce=os.urandom(12)
    ciphertext=AESGCM(key).encrypt(nonce,content,aad(kind))
    return {"schema_version":VERSION,"kind":kind,"encoding":"gzip" if kind in ASSETS else "zip",
            "nonce":b64(nonce),"ciphertext":b64(ciphertext)}


def unseal(key,kind,payload):
    expected={"schema_version","kind","encoding","nonce","ciphertext"}
    if set(payload)!=expected or payload["schema_version"]!=VERSION or payload["kind"]!=kind or payload["encoding"]!=("gzip" if kind in ASSETS else "zip"):
        raise ValueError("Unexpected sealed envelope")
    nonce=unb64(payload["nonce"]);ciphertext=unb64(payload["ciphertext"])
    if len(nonce)!=12 or not 16<=len(ciphertext)<=MAX_STATE:raise ValueError("Invalid envelope size")
    return AESGCM(key).decrypt(nonce,ciphertext,aad(kind))


def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=path.name+".",suffix=".tmp")
    try:
        with os.fdopen(fd,"wb") as f:f.write(data)
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)


def encoded(value):return json.dumps(value,separators=(",",":"),allow_nan=False).encode()


def publish(root,destination,key,*,stale_fallback=False):
    # Validate all ten before publishing any site artifact. Never publish raw provider JSON.
    payloads={}
    now=datetime.now(timezone.utc)
    for asset in ASSETS:
        source=root/f"pulse_live_{asset}.json"
        live=LiveSnapshot.model_validate_json(source.read_bytes())
        if live.asset!=asset or live.generated_at>now or (not stale_fallback and (now-live.generated_at).total_seconds()>4500):
            raise ValueError("Missing, invalid or stale current snapshot for "+asset)
        if stale_fallback:
            # Keep original observation timestamps: never pass old data off as fresh.
            live=live.model_copy(update={"forecast_status":"live_stale"})
        content=gzip.compress(live.model_dump_json().encode(),compresslevel=6)
        payloads[asset]=encoded(seal(key,asset,content))
    for a,data in payloads.items():atomic(destination/f"pulse_live_{a}.json",data)


def save_state(root,path,key):
    # Use SQLite backup to create a consistent snapshot including WAL contents.
    buf=io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp:
        db=root/"live_state.sqlite3"
        if not db.exists():raise ValueError("Worker state not found")
        target=Path(tmp)/"live_state.sqlite3"
        with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as src,sqlite3.connect(target) as dst:
            src.backup(dst)
        with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
            z.write(target,"live_state.sqlite3")
            for name in sorted(ALLOWED_STATE-{"live_state.sqlite3"}):
                src=root/name
                if src.exists() and src.is_file():z.write(src,name)
    content=buf.getvalue()
    if len(content)>MAX_STATE-16:raise ValueError("State exceeds size limit")
    atomic(path,encoded(seal(key,"state",content)))


def restore_state(path,root,key):
    if not path.exists():return False
    if path.stat().st_size>MAX_STATE*2:raise ValueError("Encrypted state exceeds size limit")
    content=unseal(key,"state",json.loads(path.read_bytes()))
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        if len(names)!=len(set(names)) or not set(names)<=ALLOWED_STATE or "live_state.sqlite3" not in names or sum(i.file_size for i in infos)>MAX_STATE:
            raise ValueError("Invalid state archive")
        for info in infos:atomic(root/info.filename,z.read(info))
    return True


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("restore","publish","save"));p.add_argument("--state-dir",type=Path,required=True)
    p.add_argument("--sealed-state",type=Path);p.add_argument("--destination",type=Path)
    p.add_argument("--stale-fallback",action="store_true",help="Re-seal last-known-good snapshots with original times and explicit stale status")
    args=p.parse_args(argv);os.umask(0o077)
    key=get_key()
    if args.action=="restore":
        if not args.sealed_state:p.error("--sealed-state required")
        restored=restore_state(args.sealed_state,args.state_dir,key)
        print("Encrypted state restored" if restored else "No prior state; starting cold")
    elif args.action=="save":
        if not args.sealed_state:p.error("--sealed-state required")
        save_state(args.state_dir,args.sealed_state,key)
        print("State protected")
    else:
        if not args.destination:p.error("--destination required")
        publish(args.state_dir,args.destination,key,stale_fallback=args.stale_fallback)
        print("All 10 snapshots sealed for private browser access")


if __name__=="__main__":
    try:main()
    except Exception as e:
        # Never print keys, decrypted data or embedded response bodies.
        raise SystemExit("Cloud sealing failed: "+type(e).__name__) from None
