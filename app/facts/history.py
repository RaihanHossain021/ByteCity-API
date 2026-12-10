"""Night-local event history and typed indexes."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from app.contracts import MISSING

KEYS = ("account_id", "customer.id", "card_id", "device_id", "counterparty.account_id")

def get_path(obj, path):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj or obj[part] is None:
            return MISSING
        obj = obj[part]
    return obj

def instant(event):
    return datetime.fromisoformat(event["ts"])

def typed_key(value):
    if isinstance(value, dict):
        return dict, tuple(sorted((k, typed_key(v)) for k, v in value.items()))
    if isinstance(value, list):
        return list, tuple(map(typed_key, value))
    return type(value), value

class History:
    def __init__(self):
        self.events = []
        self.indexes = {key: defaultdict(list) for key in KEYS}

    def append(self, event):
        stored = deepcopy(event)
        self.events.append(stored)
        for key in KEYS:
            value = get_path(stored, key)
            if value is not MISSING:
                self.indexes[key][typed_key(value)].append(stored)

    def matching(self, key, value):
        return self.indexes[key].get(typed_key(value), [])
