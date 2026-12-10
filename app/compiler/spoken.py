"""Recognize complete, unambiguous clauses of the published spoken language."""
import json
import re

from app.compiler.catalogue import REASONS
from app.compiler.resolve import LOOKUP, descriptor_key
from app.validation import OUT


REASON_WORDS = {reason.lower().replace("_", " "): reason for reason in REASONS}
OUTCOME = (
    r"(?P<decision>approve|hold|decline) it(?: for the analysts)? "
    r"(?:with no fraud reason|as (?:an? )?(?P<reason>" +
    "|".join(word for word in REASON_WORDS if word != "none") +
    r"))(?P<freeze>(?:, | and )freeze the account)?"
)
STOP = re.compile(
    r"(?:, and | and |\. (?:once that matches, )?)(?P<stop>don't check any further rules|keep checking the rest)\.?$",
    re.I,
)
FIELDS = {
    "amount": "event.amount", "payment amount": "event.amount",
    "available account balance": "account.balance", "transfer rail": "event.rail",
    "merchant country": "event.merchant.country", "merchant category": "event.merchant.category",
    "customer memo": "event.memo", "payee first-seen date": "event.counterparty.first_seen",
    "whether the payee is new": "counterparty.is_new", "account age in days": "event.customer.account_age_days",
}
PREFIX = {"at least": "gte", "no more than": "lte", "at most": "lte", "more than": "gt", "less than": "lt"}
SUFFIX = {"or more": "gte", "or less": "lte"}


def split_rule(text):
    # Quotation marks and the text inside them must be passed through verbatim.
    text = text.strip()
    if len(text) > 3000:
        return None
    stop = STOP.search(text)
    if not stop:
        return None
    body = text[:stop.start()]
    match = re.fullmatch(r"if (?P<condition>.+), (?:then )?" + OUTCOME, body, re.I | re.S)
    if match is None:
        match = re.fullmatch(OUTCOME + r" (?:when|if) (?P<condition>.+)", body, re.I | re.S)
    if match is None:
        return None
    reason = (match["reason"] or "none").lower()
    outcome = {"decision": match["decision"].upper(), "reason": REASON_WORDS[reason],
               "freeze": bool(match["freeze"])}
    return match["condition"], outcome, stop["stop"].lower().startswith("don't")


def leaf(fact, op, value):
    return {"fact": fact, "op": op, "value": value}


def history_count(types, group, filter_name, window, threshold):
    descriptor = {"measure": "count", "of": None, "event_types": sorted(types), "filter": filter_name,
                  "group_by": group, "window_minutes": int(window), "includes_current": False}
    return leaf(LOOKUP.get(descriptor_key(descriptor), "unknown.feature"), "gte", int(threshold))


def history_condition(text):
    words = text.lower()
    if match := re.fullmatch(r"(?:the customer's (?:latest sim swap was|sim was swapped)|their sim was swapped) (-?[0-9]+) minutes ago or less", words):
        return leaf("f.mins_since_sim_swap", "lte", int(match[1]))
    if re.fullmatch(r"(?:it's|it is) a transfer to a payee (?:they have|this customer has) never paid before", words):
        return leaf("counterparty.is_new", "eq", True)
    if match := re.fullmatch(r"the customer has failed to log in ([0-9]+) or more times in the ([0-9]+) minutes before this (?:one|event)", words):
        return history_count(["LOGIN"], "customer", "login_failed", match[2], match[1])
    if match := re.fullmatch(
        r"(?:the|this) account (?:has already sent|already made) (?:at least ([0-9]+)|([0-9]+) or more)"
        r" outgoing payments? \((?:transfers, mfs cash-outs, card payments or bill payments|a transfer, mfs cash-out, card payment or bill payment)\)"
        r" in the ([0-9]+) minutes before this (?:one|event)", words
    ):
        return history_count(OUT, "account", "none", match[3], match[1] or match[2])
    return None


def simple_condition(text):
    match = re.fullmatch(r"(?:the )?(" + "|".join(FIELDS) + r") (.+)", text, re.I | re.S)
    if match is None:
        return None
    fact, predicate = FIELDS[match[1].lower()], match[2]
    if predicate.lower() == "is missing or null":
        return leaf(fact, "is_missing", None)
    if predicate.lower() == "is one of an empty list of values, which is never true":
        return leaf(fact, "in", [])
    if listing := re.fullmatch(r"(contains any of these, ignoring case|is one of these|is none of these): (.+)", predicate, re.I | re.S):
        try:
            values = json.loads("[" + listing[2] + "]")
        except ValueError:
            return None
        if all(type(value) is str for value in values):
            op = {"contains any of these, ignoring case": "contains_any", "is one of these": "in", "is none of these": "not_in"}
            return leaf(fact, op[listing[1].lower()], values)
        return None
    if comparison := re.fullmatch(r"is (at least|at most|no more than|more than|less than) (-?[0-9]+)( Taka)?", predicate, re.I):
        if comparison[3] and fact not in {"event.amount", "account.balance"}:
            return None
        return leaf(fact, PREFIX[comparison[1].lower()], int(comparison[2]))
    if comparison := re.fullmatch(r"is (-?[0-9]+)( Taka)? (or more|or less)", predicate, re.I):
        if comparison[2] and fact not in {"event.amount", "account.balance"}:
            return None
        return leaf(fact, SUFFIX[comparison[3].lower()], int(comparison[1]))
    if equality := re.fullmatch(r"(is not equal to|is equal to|equals|is) (.+)", predicate, re.I | re.S):
        literal = equality[2]
        for prefix in ("the string ", "the number "):
            if literal.lower().startswith(prefix):
                literal = literal[len(prefix):]
                break
        else:
            prefix = None
        try:
            value = json.loads(literal)
        except ValueError:
            return None
        if prefix == "the string " and type(value) is not str or prefix == "the number " and type(value) is not int:
            return None
        if type(value) in (str, int, bool) or value is None:
            return leaf(fact, "neq" if equality[1].lower() == "is not equal to" else "eq", value)
    return None


def local_condition(text, depth=0):
    if depth > 8:
        return None
    if text.lower() == "all of an empty list of conditions are met, which is always true":
        return {"all": []}
    result = simple_condition(text) or history_condition(text)
    if result is not None:
        return result
    if text.lower().startswith("it is not the case that "):
        child = local_condition(text[len("it is not the case that "):], depth + 1)
        return {"not": child} if child is not None else None
    # Only split explicit binary groups with one unambiguous separator.
    # Route quoted groups to Gemini to preserve embedded punctuation and words.
    if '"' not in text:
        # Commas inside the spoken list of payment kinds belong to the leaf.
        clauses = re.split(r", (?![^()]*\))", text)
        if len(clauses) in (2, 3) and clauses[-1].lower().startswith("and "):
            if clauses[0].lower().startswith("three things come together: "):
                if len(clauses) != 3:
                    return None
                clauses[0] = clauses[0][len("three things come together: "):]
            clauses[-1] = re.sub(r"^and (?:on top of both of those )?", "", clauses[-1], flags=re.I)
            clauses = [re.sub(r"^and ", "", clause, flags=re.I) for clause in clauses]
            children = [local_condition(clause, depth + 1) for clause in clauses]
            if all(child is not None for child in children):
                return {"all": children}
        for prefix, separator, group in [("both ", " and ", "all"), ("either ", " or ", "any")]:
            if text.lower().startswith(prefix):
                body = text[len(prefix):]
                if body.lower().count(separator) > 5:
                    return None
                # A comparator ("or more") or payment list can contain "or".
                # Accept a split only when both operands parse completely.
                candidates = []
                for boundary in re.finditer(separator, body, re.I):
                    left = local_condition(body[:boundary.start()], depth + 1)
                    if left is not None:
                        right = local_condition(body[boundary.end():], depth + 1)
                        if right is not None:
                            candidates.append([left, right])
                if len(candidates) == 1:
                    return {group: candidates[0]}
    return None
