"""Resolve facts once per evaluation context; failed computations become missing."""
import logging
from app.contracts import MISSING
from app.facts.builtins import BUILTINS, compute as builtin
from app.facts.features import FEATURES, compute
from app.facts.history import get_path

logger = logging.getLogger(__name__)

def get_fact(name, ctx):
    if name in ctx.facts:
        return ctx.facts[name]
    try:
        if name.startswith("event."):
            value = get_path(ctx.event, name[6:])
        elif name in BUILTINS:
            value = builtin(name, ctx)
        elif name in FEATURES:
            value = compute(FEATURES[name], ctx.event, ctx.session.history)
        else:
            value = MISSING
    except Exception:
        logger.exception("Failed to compute fact %s", name)
        value = MISSING
    ctx.facts[name] = value
    return value
