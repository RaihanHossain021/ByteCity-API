"""Stable HTTP error envelopes and fresh ACK bodies."""

ERROR_STATUS = {
    "MALFORMED_JSON": 400,
    "MISSING_FIELD": 400,
    "INVALID_FIELD": 400,
    "UNKNOWN_TYPE": 400,
    "UNKNOWN_SESSION": 400,
    "UNKNOWN_ACCOUNT": 400,
    "PAYLOAD_MISMATCH": 409,
    "STALE_SEQ": 409,
    "COMPILATION_FAILED": 422,
    "INTERNAL_ERROR": 500,
    "NOT_IMPLEMENTED": 501,  # Phase 0 only; remove when the pipeline is wired.
}


def error(code: str) -> tuple[int, dict[str, str]]:
    return ERROR_STATUS[code], {"error": code}


class ApiError(Exception):
    def __init__(self, code: str):
        self.code = code
        self.status, self.body = error(code)
        super().__init__(code)


def ack() -> dict:
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
