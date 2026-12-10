import asyncio
from copy import deepcopy
import pytest
from app.errors import ApiError
from app.sequencer import Sequencer

async def test_out_of_order_duplicates_and_mismatch():
    processed = []
    async def process(event):
        processed.append(event["seq"])
        return 200, {"seq":event["seq"]}
    q = Sequencer(process, 100)
    try:
        assert await q.submit({"seq":1}) == (200,{"seq":1})
        tasks = [asyncio.create_task(q.submit({"seq":n})) for n in (4,4,3,2)]
        assert [r[1]["seq"] for r in await asyncio.gather(*tasks)] == [4,4,3,2]
        assert processed == [1,2,3,4]
        assert await q.submit({"seq":4, "received_at":"new"}) == (200,{"seq":4})
        with pytest.raises(ApiError, match="PAYLOAD_MISMATCH"):
            await q.submit({"seq":4,"changed":True})
    finally:
        await q.close()

async def test_gap_deadline_is_not_extended_and_late_event_is_stale():
    async def process(event):
        return 200, {"seq":event["seq"]}
    q = Sequencer(process, 80)
    try:
        await q.submit({"seq":1})
        began = asyncio.get_running_loop().time()
        first = asyncio.create_task(q.submit({"seq":3}))
        await asyncio.sleep(.045)
        second = asyncio.create_task(q.submit({"seq":4}))
        await asyncio.wait_for(asyncio.gather(first,second), .075)
        assert asyncio.get_running_loop().time() - began < .15
        for _ in range(2):
            with pytest.raises(ApiError, match="STALE_SEQ"):
                await q.submit({"seq":2})
    finally:
        await q.close()

async def test_cancelling_waiter_does_not_cancel_shared_processing():
    async def process(event):
        await asyncio.sleep(.01)
        return 422, {"error":"COMPILATION_FAILED"}
    q = Sequencer(process, 30)
    try:
        await q.submit({"seq":1})
        waiter = asyncio.create_task(q.submit({"seq":3}))
        await asyncio.sleep(.005)
        waiter.cancel()
        await asyncio.gather(waiter,return_exceptions=True)
        result = await asyncio.wait_for(q.submit({"seq":3}),.2)
        assert result == (422,{"error":"COMPILATION_FAILED"})
        result[1]["error"] = "mutated"
        assert (await q.submit({"seq":3}))[1]["error"] == "COMPILATION_FAILED"
    finally:
        await q.close()

async def test_new_gap_gets_new_deadline():
    seen = []
    async def process(event):
        seen.append(event["seq"])
        return 200, {}
    q = Sequencer(process, 40)
    try:
        await q.submit({"seq":1})
        began = asyncio.get_running_loop().time()
        await asyncio.gather(q.submit({"seq":3}),q.submit({"seq":5}))
        assert seen == [1,3,5]
        assert asyncio.get_running_loop().time() - began >= .075
    finally:
        await q.close()
