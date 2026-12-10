"""Compile rule fixtures against the configured LLM and compare expected ASTs."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from app.compiler.cache import Compiler, CompilationFailed
from app.compiler.llm import LLMClient
from app.config import Settings

def normalized(condition):
    if condition.get("op") in ("in", "contains_any") and condition.get("value") == []:
        return {"any": []}
    if "all" in condition or "any" in condition:
        key = "all" if "all" in condition else "any"
        children = []
        for child in condition[key]:
            child = normalized(child)
            if set(child) == {key}:
                children.extend(child[key])
            else:
                children.append(child)
        if len(children) == 1:
            return children[0]
        return {key: sorted(children,key=lambda v:json.dumps(v,sort_keys=True,ensure_ascii=False))}
    if "not" in condition:
        return {"not":normalized(condition["not"])}
    return condition

def matches(actual, expected):
    return (actual["then"] == expected["then"] and actual["stop"] == expected["stop"]
            and normalized(actual["when"]) == normalized(expected["when"]))

async def run(path, timeout=None, interval=0):
    load_dotenv(encoding="utf-8-sig")
    settings = Settings.from_env()
    if not settings.llm_model or not settings.llm_api_key:
        print("Configure LLM_PROVIDER, LLM_MODEL and LLM_API_KEY in .env first.",file=sys.stderr)
        return 2
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    client = LLMClient(settings)
    compiler = Compiler(client,timeout or settings.compile_timeout_s)
    failures = 0
    try:
        for i,case in enumerate(cases,1):
            if i > 1 and interval:
                await asyncio.sleep(interval)
            text = case if isinstance(case,str) else case["text"]
            value = {"version":"check","default":{"decision":"APPROVE","reason":"NONE"},
                     "rules":[{"id":str(i),"priority":0,"enabled":True,"text":text}]}
            began = time.perf_counter()
            try:
                compiled = (await compiler.compile_ruleset(value))["rules"][0]
            except CompilationFailed as exc:
                print(f"{i}: COMPILATION_FAILED {exc} ({time.perf_counter()-began:.2f}s)",flush=True)
                failures += 1
                continue
            expected = case.get("expected") if isinstance(case,dict) else None
            ok = expected is None or matches(compiled,expected)
            failures += not ok
            print(f"{i}: {'PASS' if ok else 'DIFF'} ({time.perf_counter()-began:.2f}s)",flush=True)
            print(json.dumps(compiled,ensure_ascii=True,sort_keys=True))
        print(f"{len(cases)} rules, {failures} failures")
        return 1 if failures else 0
    finally:
        await compiler.close()
        await client.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",type=Path)
    parser.add_argument("--interval",type=float,default=0,help="Seconds between cases to respect provider request quotas")
    args=parser.parse_args()
    try:
        if args.interval < 0:
            raise ValueError("interval must not be negative")
        return asyncio.run(run(args.file,interval=args.interval))
    except (OSError,ValueError,KeyError,TypeError):
        parser.exit(2,"Invalid fixture or configuration. Expected a list of texts or {text, expected} objects.\n")

if __name__ == "__main__":
    raise SystemExit(main())
