"""JSON that browsers can read: NaN and +/-inf become null.

Python's json writes NaN/Infinity by default, which is not valid JSON:
JSON.parse in the browser throws on it and the whole page fails to load.
Every report file the frontend reads is written through ``dumps``.
"""
from __future__ import annotations

import json
import math

import numpy as np


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.ndarray):
        return clean(x.tolist())
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def dumps(obj, **kw) -> str:
    return json.dumps(clean(obj), allow_nan=False, **kw)
