"""
Generated message types (interfaces/atc.idl -> interfaces/generated/python).

The generated package is top-level `atc` (its type names are resolved as
"atc.v1.X"), so its folder goes on sys.path once, here. Everything else
imports the types as `from bus import v1`.
"""

import os
import sys

_GENERATED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "interfaces", "generated", "python",
)
if _GENERATED not in sys.path:
    sys.path.insert(0, _GENERATED)

from atc import v1  # noqa: E402  (after the path is set)

__all__ = ["v1"]
