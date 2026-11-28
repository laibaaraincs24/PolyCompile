"""Shared exceptions and small helpers for the built-in C/C++ subset compiler."""
import re


class Unsupported(Exception):
    """Valid C/C++ that is outside the built-in subset (the native toolchain path takes over)."""


class SemanticError(ValueError):
    """A rule of the language is violated (undeclared name, bad types, ...)."""


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "a": "\a", "b": "\b", "f": "\f", "v": "\v",
            "\\": "\\", "'": "'", '"': '"', "?": "?"}


def decode_escapes(text: str) -> str:
    """Decode the C escape sequences inside a string/char literal body."""
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch != "\\" or i + 1 >= len(text):
            out.append(ch); i += 1; continue
        nxt = text[i + 1]
        if nxt == "x":
            m = re.match(r"[0-9a-fA-F]+", text[i + 2:])
            if m: out.append(chr(int(m.group(), 16) & 0xFF)); i += 2 + len(m.group()); continue
        if nxt in "01234567":
            m = re.match(r"[0-7]{1,3}", text[i + 1:])
            out.append(chr(int(m.group(), 8))); i += 1 + len(m.group()); continue
        out.append(_ESCAPES.get(nxt, nxt)); i += 2
    return "".join(out)
