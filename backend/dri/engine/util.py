import hashlib
import json
from datetime import datetime


def _default(o):
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    raise TypeError(f"not JSON serializable: {type(o).__name__}")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=_default, allow_nan=False)


def sha256_hex(obj) -> str:
    data = obj if isinstance(obj, (bytes, bytearray)) else canonical_json(obj).encode()
    return hashlib.sha256(data).hexdigest()


def jsonable(obj):
    """Round-trip through canonical JSON so values are safe for JSON columns."""
    return json.loads(canonical_json(obj))
