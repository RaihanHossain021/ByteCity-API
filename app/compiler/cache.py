"""Text-hash cache with in-flight sharing and bounded compilation."""
import asyncio
import hashlib
import logging
from copy import deepcopy
from app.compiler.check import check
from app.compiler.resolve import resolve

logger = logging.getLogger(__name__)

class CompilationFailed(Exception):
    pass

class Compiler:
    def __init__(self, translate, timeout=6):
        self.translate = translate
        self.timeout = timeout
        self.cache = {}
        self.pending = {}

    async def _translate(self, text):
        async with asyncio.timeout(self.timeout):
            result = await self.translate(text)
            if not isinstance(result, dict) or "when" not in result:
                raise ValueError("Compiler returned invalid AST")
            result = dict(result, when=resolve(result["when"]))
            check(result)
            return result

    async def _cached(self, text):
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self.cache:
            return deepcopy(self.cache[key])
        task = self.pending.get(key)
        if task is None:
            task = self.pending[key] = asyncio.create_task(self._translate(text))
            def completed(done):
                if not done.cancelled() and done.exception() is None:
                    self.cache[key] = deepcopy(done.result())
                if self.pending.get(key) is done:
                    self.pending.pop(key, None)
            task.add_done_callback(completed)
        try:
            result = await asyncio.shield(task)
            self.cache[key] = deepcopy(result)
            return deepcopy(result)
        finally:
            if task.done():
                self.pending.pop(key, None)

    async def compile_ruleset(self, ruleset):
        try:
            async with asyncio.timeout(self.timeout):
                # Disabled rules are skipped completely, including compilation.
                active = [r for r in ruleset["rules"] if r["enabled"]]
                results = await asyncio.gather(*(self._cached(r["text"]) for r in active))
            rules = [dict(ast, id=r["id"], priority=r["priority"], enabled=True) for r,ast in zip(active, results)]
            return {"version": ruleset["version"], "default": deepcopy(ruleset["default"]), "rules": rules}
        except Exception as exc:
            # Do not log payloads or HTTP exceptions, which may contain secrets.
            logger.warning("Ruleset compilation failed (%s)", type(exc).__name__)
            raise CompilationFailed from None

    async def close(self):
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.pending.clear()
