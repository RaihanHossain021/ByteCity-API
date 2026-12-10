"""Replay fixtures and run three concurrent banking nights against an HTTP server."""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import time
import uuid

import httpx

if __package__ in (None, ""):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.replay import replay, strict_equal

ROOT=Path(__file__).resolve().parents[1]

def fresh(data, prefix):
    data=deepcopy(data)
    names={}
    for item in data["deliveries"]:
        for delivery in (item if isinstance(item,list) else [item]):
            event=delivery["event"]
            original=event["session_id"]
            event["session_id"]=names.setdefault(original,prefix+"-"+original)
    return data

async def ready(client):
    deadline=time.monotonic()+90
    while True:
        try:
            response=await client.get("/health",timeout=5)
            if response.status_code == 200 and response.json() == {"status":"ok"}:
                return
        except (httpx.RequestError,ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Health endpoint did not become ready within 90 seconds")
        await asyncio.sleep(2)

async def burst(client, prefix):
    night=json.loads((ROOT/"nights/night0.json").read_text(encoding="utf-8"))
    start=night["deliveries"][0]["event"]
    template=night["deliveries"][5]["event"]
    async def post(event):
        began=time.perf_counter()
        response=await client.post("/decide",json=event)
        return response,time.perf_counter()-began
    ids=[prefix+"-burst-"+str(i) for i in range(3)]
    failures=[]
    for sid in ids:
        value=deepcopy(start)
        value["session_id"]=sid
        value["config"]["accounts"][0]["balance"]=10000
        response,_=await post(value)
        if response.status_code != 200 or response.json().get("decision") != "ACK":
            failures.append("Burst SESSION_START did not ACK")
    if failures:
        return failures,[]
    events=[]
    for sid in ids:
        for seq in range(2,32):
            event=deepcopy(template)
            ts=(datetime.fromisoformat(template["ts"])+timedelta(seconds=seq)).isoformat()
            event.update(session_id=sid,seq=seq,ts=ts,received_at=ts,amount=1000)
            events.append(event)
    results=await asyncio.gather(*(post(e) for e in events))
    for event,(response,elapsed) in zip(events,results):
        offset=event["seq"]-2
        approved=offset < 10
        expected={
            "decision":"APPROVE" if approved else "DECLINE",
            "reason_codes":["NONE" if approved else "INSUFFICIENT_FUNDS"],
            "matched_rules":[], "actions":[],
            "balance_after":max(0,9000-offset*1000),
        }
        if approved:
            expected["facts"]={"f.mins_since_sim_swap":None,"counterparty.is_new":True,"f.out_count_10m":offset}
        try:
            actual=response.json()
            actual={k:v for k,v in actual.items() if k != "explanation"}
        except (ValueError,AttributeError):
            actual=None
        if response.status_code != 200 or not strict_equal(actual,expected):
            failures.append(f"Burst mismatch session={event['session_id']} seq={event['seq']}")
        if elapsed >= 8:
            failures.append("Burst response exceeded 8 seconds")
    # Replaying an approved withdrawal must reproduce the first balance and facts.
    duplicate,_=await post(events[0])
    if duplicate.status_code != results[0][0].status_code or duplicate.json() != results[0][0].json():
        failures.append("Duplicate did not replay the stored response")
    return failures,[elapsed for _,elapsed in results]

async def cold_compile(client, prefix):
    night=json.loads((ROOT/"nights/night0.json").read_text(encoding="utf-8"))
    failures=[]
    threshold=7000 + int(uuid.uuid4().hex[:8],16) % 1000000000
    opening_balance=threshold + 3000
    texts=[
        f"If the amount is at least {threshold} Taka, decline it as card testing, and don't check any further rules.",
        f"Decline it as card testing when the amount is {threshold} Taka or more, and don't check any further rules.",
        f"If the amount is more than {threshold-1} Taka, decline it as card testing, and don't check any further rules.",
        f"If this payment is for a sum of at least {threshold} Taka, decline it as card testing, and don't check any further rules.",
    ]
    for i,text in enumerate(texts):
        sid=prefix+"-cold-"+str(i)
        start=deepcopy(night["deliveries"][0]["event"])
        start["session_id"]=sid
        start["config"]["accounts"][0]["balance"]=opening_balance
        start["config"]["rules"]["rules"]=[{"id":"COLD","priority":1,"enabled":True,"text":text}]
        response=await client.post("/decide",json=start)
        if response.status_code != 200 or response.json().get("decision") != "ACK":
            failures.append(f"Cold compiler case {i+1}: SESSION_START returned {response.status_code}")
            continue
        for seq,amount,decision in [(2,1,"APPROVE"),(3,threshold,"DECLINE")]:
            event=deepcopy(night["deliveries"][5]["event"])
            ts=(datetime.fromisoformat(event["ts"])+timedelta(seconds=seq)).isoformat()
            event.update(session_id=sid,seq=seq,amount=amount,ts=ts,received_at=ts)
            response=await client.post("/decide",json=event)
            expected={"decision":decision,"reason_codes":["NONE" if seq==2 else "CARD_TESTING"],
                      "matched_rules":[] if seq==2 else ["COLD"],"actions":[],"balance_after":opening_balance-1,"facts":{}}
            actual=response.json()
            actual={k:v for k,v in actual.items() if k != "explanation"}
            if response.status_code != 200 or not strict_equal(actual,expected):
                failures.append(f"Cold compiler case {i+1}: wrong decision at seq {seq}")
    return failures


async def verify(url, skip_night0=False, cold_compiler=False):
    prefix="verify-"+uuid.uuid4().hex[:12]
    failures=[]
    async with httpx.AsyncClient(base_url=url.rstrip("/"),timeout=8,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100)) as client:
        await ready(client)
        print("Health: PASS",flush=True)
        if cold_compiler:
            diffs=await cold_compile(client,prefix)
            failures.extend(diffs)
            print(f"Cold compiler: 4 fresh rule texts (including Gemini fallback), {len(diffs)} diffs",flush=True)
            for diff in diffs:
                print(diff,flush=True)
        fixtures=sorted((ROOT/"nights").glob("custom_*.json"))
        if not skip_night0:
            fixtures.insert(0,ROOT/"nights/night0.json")
        for path in fixtures:
            data=fresh(json.loads(path.read_text(encoding="utf-8")),prefix+"-"+path.stem)
            count,diffs=await replay(data,client)
            print(f"{path.name}: {count} deliveries, {len(diffs)} diffs",flush=True)
            for diff in diffs:
                print(diff,flush=True)
            failures.extend(diffs)
        diffs,latencies=await burst(client,prefix)
        failures.extend(diffs)
        for diff in diffs:
            print(diff,flush=True)
        if latencies:
            p99=sorted(latencies)[math.ceil(len(latencies)*.99)-1]
            print(f"Burst (new connections): 3 nights x 30 requests, {len(diffs)} diffs; p99={p99:.3f}s, max={max(latencies):.3f}s",flush=True)
        # A second independent set of nights measures cached rules with reused connections.
        diffs,latencies=await burst(client,prefix+"-steady")
        failures.extend(diffs)
        for diff in diffs:
            print(diff,flush=True)
        if latencies:
            p99=sorted(latencies)[math.ceil(len(latencies)*.99)-1]
            print(f"Burst (reused connections): 3 nights x 30 requests, {len(diffs)} diffs; p99={p99:.3f}s, max={max(latencies):.3f}s",flush=True)
        print(f"Verification: {'PASS' if not failures else 'FAIL'}",flush=True)
    return 1 if failures else 0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url",default="http://127.0.0.1:8000")
    parser.add_argument("--skip-night0",action="store_true")
    parser.add_argument("--cold-compiler",action="store_true",help="Also test uncached rule texts and boundary decisions")
    args=parser.parse_args()
    try:
        return asyncio.run(verify(args.url,args.skip_night0,args.cold_compiler))
    except (httpx.RequestError,RuntimeError) as exc:
        print(f"Verification failed: {type(exc).__name__}")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
