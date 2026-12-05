# -*- coding: utf-8 -*-
"""Canonical text normalization used by the BYOD verifier.

Rules (fixed):
  1. html.unescape
  2. remove zero-width / format characters and C0 controls (keep whitespace)
  3. unicodedata.normalize("NFKC", ...)
  4. collapse all whitespace runs to one ASCII space
  5. strip
"""
from __future__ import annotations

import html
import re
import unicodedata

_ZERO = dict.fromkeys(map(ord, "\u200b\ufeff\u200c\u200d\u2060\u00ad"), None)
_CTRL = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]")
_WS = re.compile(r"\s+")


def canonicalize_text(text: str) -> str:
    s = html.unescape(text)
    s = s.translate(_ZERO)
    s = _CTRL.sub("", s)
    s = unicodedata.normalize("NFKC", s)
    s = _WS.sub(" ", s)
    return s.strip()


if __name__ == "__main__":
    cases = [
        ("\uff21\uff22\uff23\u3000\uff11\uff12\uff13", "ABC 123"),
        ("foo\u00adbar", "foobar"),
        ("A &amp; B", "A & B"),
        ("A\r\nB\rC", "A B C"),
        ("\u200bA\ufeffB", "AB"),
        ("\uff21\uff0c\uff22", "A,B"),
    ]
    for raw, want in cases:
        got = canonicalize_text(raw)
        if got != want:
            raise SystemExit("canonicalize_text mismatch: %r -> %r != %r" % (raw, got, want))
    print("canonicalize_text OK", len(cases))
