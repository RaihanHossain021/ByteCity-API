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

async def verify(url, skip_night0=False):
    prefix="verify-"+uuid.uuid4().hex[:12]
    failures=[]
    async with httpx.AsyncClient(base_url=url.rstrip("/"),timeout=8,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100)) as client:
        await ready(client)
        print("Health: PASS",flush=True)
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
            print(f"Burst: 3 nights x 30 requests, {len(diffs)} diffs; p99={p99:.3f}s, max={max(latencies):.3f}s",flush=True)
        print(f"Verification: {'PASS' if not failures else 'FAIL'}",flush=True)
    return 1 if failures else 0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url",default="http://127.0.0.1:8000")
    parser.add_argument("--skip-night0",action="store_true")
    args=parser.parse_args()
    try:
        return asyncio.run(verify(args.url,args.skip_night0))
    except (httpx.RequestError,RuntimeError) as exc:
        print(f"Verification failed: {type(exc).__name__}")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
