from __future__ import annotations
import os

def assert_file_exists(path: str) -> None:
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")

def clamp_int(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(v)))
