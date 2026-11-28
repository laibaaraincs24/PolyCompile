"""Dedicated JAVASCRIPT frontend entry point using its native syntax toolchain."""
from .native_frontend import analyze_native


def analyze(source: str):
    return analyze_native(source, "javascript")
