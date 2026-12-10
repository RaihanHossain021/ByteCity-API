"""Serialize each night, share duplicate futures, and skip lost sequence slots."""
import asyncio
import json
import logging
from copy import deepcopy
from app.errors import ApiError, error

logger = logging.getLogger(__name__)

def canonical(event):
    # Receipt metadata changes on retransmission but never affects processing.
    return json.dumps({k: v for k, v in event.items() if k != "received_at"},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=False)

class Sequencer:
    def __init__(self, process, gap_timeout_ms):
        self.process = process
        self.gap_seconds = gap_timeout_ms / 1000
        self.next_seq = 1
        self.lock = asyncio.Lock()
        self.slots = {}
        self.buffer = {}
        self.wake = asyncio.Event()
        self.worker = None

    async def submit(self, event):
        seq, payload = event["seq"], canonical(event)
        async with self.lock:
            if seq in self.slots:
                old_payload, future = self.slots[seq]
                if payload != old_payload:
                    raise ApiError("PAYLOAD_MISMATCH")
            elif seq < self.next_seq:
                raise ApiError("STALE_SEQ")
            else:
                future = asyncio.get_running_loop().create_future()
                self.slots[seq] = payload, future
                self.buffer[seq] = deepcopy(event)
                self.wake.set()
                if self.worker is None:
                    self.worker = asyncio.create_task(self._run())
        return deepcopy(await asyncio.shield(future))

    async def _run(self):
        deadline = None
        loop = asyncio.get_running_loop()
        while True:
            async with self.lock:
                if self.next_seq in self.buffer:
                    event = self.buffer.pop(self.next_seq)
                    try:
                        response = await self.process(event)
                    except Exception:
                        logger.exception("Event processor failed")
                        response = error("INTERNAL_ERROR")
                    self.slots[self.next_seq][1].set_result(deepcopy(response))
                    self.next_seq += 1
                    deadline = None
                    continue
                if not self.buffer:
                    self.worker = None
                    return
                if deadline is None:
                    deadline = loop.time() + self.gap_seconds
                remaining = deadline - loop.time()
                if remaining <= 0:
                    self.next_seq = min(self.buffer)
                    deadline = None
                    continue
                self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), remaining)
            except TimeoutError:
                pass

    async def close(self):
        if self.worker is not None:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
            self.worker = None
        for _, future in self.slots.values():
            if not future.done():
                future.cancel()
