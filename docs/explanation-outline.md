# Explanation video outline (3–5 minutes)

This is a recording outline, not a finished video or submission.

1. Show the deployed `/health` response and state the two API endpoints.
2. Open `app/main.py`: raw JSON validation, a session registry, and one sequencer per night.
3. Open `app/sequencer.py`: same-sequence requests share a stored result; different payloads
   return 409; buffered events are drained in order; a missing sequence is skipped after 1500 ms.
4. Open `app/compiler/`: Gemini translates English into an AST, exact descriptors select
   published features, validation rejects bad output, and text hashes cache translations.
5. Open `app/facts/features.py` and `app/engine/evaluator.py`: one registry handles all
   49 features; missing values stay missing, booleans differ from numbers, and windows
   include their endpoints. Rules updated mid-night still see the full processed history.
6. Open `app/pipeline.py`: incoming credits, freeze/funds checks, rules, capacity,
   final freeze, and ledger effects. Explain reserve/release/capture and internal credits.
7. Run the test suite and live verification command from `DEPLOYMENT.md`. Show the
   actual output, including diffs, latency, and any remaining provider limits.
8. Close with operational constraints: one process/worker, no restarts during live
   nights, and sufficient LLM quota. Mention the isolated multi-match policy assumption.
