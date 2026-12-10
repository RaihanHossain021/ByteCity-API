"""Replay the local delivery format documented in nights/README.md."""

import argparse
import asyncio
import json
import math
from pathlib import Path
from typing import Any

import httpx

GRADED_FIELDS = {"decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts", "error", "status"}


def normalize_fixture(data):
    """Adapt official Night 0 status/body and wave metadata to local deliveries."""
    if not isinstance(data, dict) or not isinstance(data.get("deliveries"), list):
        return data
    deliveries = data["deliveries"]
    if not deliveries or not all(isinstance(d, dict) and "status" in d and "body" in d for d in deliveries):
        return data
    result, consumed = [], set()
    def adapt(delivery):
        return {"event": delivery["event"], "expected": {"status": delivery["status"], "body": delivery["body"]}}
    for index, delivery in enumerate(deliveries):
        if index in consumed:
            continue
        if delivery.get("wave", "seq") == "seq":
            result.append(adapt(delivery))
            continue
        block = delivery.get("block")
        group = [(i,d) for i,d in enumerate(deliveries) if d.get("block") == block and d.get("wave", "seq") != "seq"]
        metadata = data.get("waves", [])
        order = metadata[block].get("order", []) if type(block) is int and 0 <= block < len(metadata) else []
        if order:
            positions = {seq:i for i,seq in enumerate(order)}
            group.sort(key=lambda item:positions.get(item[1]["event"]["seq"], len(order)))
        result.append([adapt(d) for _,d in group])
        consumed.update(i for i,_ in group)
    return {"deliveries":result}


def strict_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(strict_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def validate_deliveries(data: Any) -> list[list[dict]]:
    if not isinstance(data, dict) or not isinstance(data.get("deliveries"), list) or not data["deliveries"]:
        raise ValueError("Fixture must contain a nonempty deliveries list; see nights/README.md")
    waves = []
    for item in data["deliveries"]:
        wave = item if isinstance(item, list) else [item]
        if not wave:
            raise ValueError("Delivery waves cannot be empty")
        for delivery in wave:
            if not isinstance(delivery, dict):
                raise ValueError("Each delivery must be an object")
            expected = delivery.get("expected")
            if (not isinstance(expected, dict) or type(expected.get("status")) is not int
                    or not 100 <= expected["status"] <= 599 or not isinstance(expected.get("body"), dict)):
                raise ValueError("Each delivery needs expected.status (HTTP integer) and expected.body (object)")
            if delivery.get("method", "POST") not in ("POST", "GET"):
                raise ValueError("Delivery method must be GET or POST")
            path = delivery.get("path", "/decide")
            if path not in ("/decide", "/health"):
                raise ValueError("Delivery path must be /decide or /health")
            if delivery.get("method", "POST") == "POST" and not isinstance(delivery.get("event"), dict):
                raise ValueError("POST delivery needs an event object")
            if not (GRADED_FIELDS & expected["body"].keys()):
                raise ValueError("Expected body must contain at least one graded field")
        waves.append(wave)
    return waves


async def replay(data: Any, client: httpx.AsyncClient) -> tuple[int, list[str]]:
    waves = validate_deliveries(normalize_fixture(data))
    failures: list[str] = []
    count = 0

    async def send(delivery: dict, index: int) -> list[str]:
        label = f"delivery {index}"
        try:
            response = await client.request(
                delivery.get("method", "POST"), delivery.get("path", "/decide"),
                **({"json": delivery["event"]} if "event" in delivery else {}),
            )
        except httpx.RequestError as exc:
            return [f"{label}: request failed: {exc}"]
        expected = delivery["expected"]
        differences = []
        if response.status_code != expected["status"]:
            differences.append(f"{label}: status expected {expected['status']}, got {response.status_code}")
        try:
            actual = response.json()
        except ValueError:
            return differences + [f"{label}: response is not JSON"]
        if not isinstance(actual, dict):
            return differences + [f"{label}: response is not an object"]
        wanted = {k: v for k, v in expected["body"].items() if k in GRADED_FIELDS}
        got = {k: v for k, v in actual.items() if k in GRADED_FIELDS}
        if not strict_equal(wanted, got):
            differences.append(f"{label}: body expected {wanted!r}, got {got!r}")
        return differences

    for wave in waves:
        results = await asyncio.gather(*(send(delivery, count + i + 1) for i, delivery in enumerate(wave)))
        count += len(wave)
        for differences in results:
            failures.extend(differences)
    return count, failures


async def run(args: argparse.Namespace) -> int:
    data = json.loads(args.file.read_text(encoding="utf-8-sig"))
    async with httpx.AsyncClient(base_url=args.url, timeout=args.timeout) as client:
        count, failures = await replay(data, client)
    for failure in failures:
        print(failure)
    print(f"{count} deliveries, {len(failures)} diffs")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()
    try:
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("timeout must be positive")
        return asyncio.run(run(args))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Replay error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
