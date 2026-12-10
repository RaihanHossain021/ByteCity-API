"""Text-hash cache with in-flight sharing and bounded compilation."""
import asyncio
import hashlib
import logging
import httpx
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

    async def _attempt(self, text):
        try:
            result = await self.translate(text)
            if not isinstance(result, dict) or "when" not in result:
                raise ValueError("Compiler returned invalid AST")
            result = dict(result, when=resolve(result["when"]))
            if isinstance(result.get("then"), dict):
                result["then"] = {"freeze": False, **result["then"]}
            check(result)
            return result, None
        except Exception as exc:
            failure = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                failure += "_" + str(exc.response.status_code)
            return None, failure

    async def _translate(self, text):
        tasks = []
        try:
            async with asyncio.timeout(self.timeout):
                first = asyncio.create_task(self._attempt(text))
                tasks.append(first)
                done, _ = await asyncio.wait([first], timeout=min(2.0, self.timeout / 2))
                if done and first.result()[0] is not None:
                    return first.result()
                # Retry invalid output, or hedge a slow request within the same budget.
                second = asyncio.create_task(self._attempt(text))
                tasks.append(second)
                pending = set(tasks)
                failure = "CompilationFailed"
                while pending:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        result, failure = task.result()
                        if result is not None:
                            return result, None
                return None, failure
        except Exception as exc:
            return None, type(exc).__name__
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _cached(self, text):
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self.cache:
            return deepcopy(self.cache[key])
        task = self.pending.get(key)
        if task is None:
            task = self.pending[key] = asyncio.create_task(self._translate(text))
            def completed(done):
                if not done.cancelled() and done.exception() is None and done.result()[0] is not None:
                    self.cache[key] = deepcopy(done.result()[0])
                if self.pending.get(key) is done:
                    self.pending.pop(key, None)
            task.add_done_callback(completed)
        result, failure = await asyncio.shield(task)
        if failure is not None:
            raise CompilationFailed(failure)
        self.cache[key] = deepcopy(result)
        return deepcopy(result)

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
            failure = str(exc) if isinstance(exc, CompilationFailed) else type(exc).__name__
            logger.warning("Ruleset compilation failed (%s)", failure)
            raise CompilationFailed(failure) from None

    async def close(self):
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.pending.clear()
