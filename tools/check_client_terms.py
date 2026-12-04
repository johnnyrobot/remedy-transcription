#!/usr/bin/env python3
"""Fail when a tracked file or path contains a client identifier.

This repository is public, so the tree must not name a customer. Only client
names, abbreviations and domain stems are guarded; general words describing
who the app is for are intentionally not.

The terms are stored only as salted SHA-256 hashes of normalized, lowercased
word n-grams (1-3 words), so this file never republishes them. Matching is
exact per n-gram: a plural needs its own hash. Very common words that would
produce unavoidable false positives are left out and handled by review instead.

Run from the repo root: python3 tools/check_client_terms.py
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

_SALT = "remedy-client-guard:v1:"
MAX_NGRAM = 3

# term_hash() of each client identifier. To add one, compute
# ``python -c 'import check_client_terms as G; print(G.term_hash("..."))'``
# locally and paste only the digest here, never the term.
CLIENT_TERM_HASHES: frozenset[str] = frozenset({
    # client names, abbreviations and domain stems
    "aaae205df312fbff4537184536dcd69b622ffc92c0cc3ce07203a9f1916d7ed2",
    "7c496b570bfedb5e80f7dbefb0706212009b9fe69d6300a11ee9bf6ecc5d10e5",
    "50766c0665219271790bdaa83d2f8811fd6fd5bc0fa18103df9c93f285af4c5d",
    "79d2cadd23b426cb88d6c7464779140c5169b60b221172265e1501aa4a74b5c5",
    "60c04077b88f19060bbd8b6a20f7dce2cb0b89098dcb9bc3ee2333b836b463fd",
    "de26100b47bcaa4eee57e34558959fd91f93869e440607baf5e920961dad3b90",
    "875c1537d2554c81dfd18af9bd4561548e4634920ff52f1bb6ea913f08572bc5",
})

# Exact strings removed before matching. Keep this explicit and minimal: add an
# entry only for a legitimate, non-client use that a hashed term collides with.
ALLOWED_STRINGS: tuple[str, ...] = ()

_WORD = re.compile(r"[a-z0-9]+")
_CAMEL_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
# _CAMEL_WORD reads "ABCchatbots" as "AB" + "Cchatbots", so an abbreviation
# glued onto a lowercase word loses its last letter. This pass keeps a maximal
# run of 2+ capitals whole and emits the lowercase remainder on its own. A lone
# capital stays with its word ("Word" stays "word"). "ABCWord" is ambiguous and
# this pass reads it as "abcw" + "ord"; _CAMEL_WORD covers "abc" + "word".
_GLUED_ACRONYM = re.compile(r"[A-Z]{2,}(?=[a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
_CASED_TOKENIZERS = (_CAMEL_WORD, _GLUED_ACRONYM)


def term_hash(term: str) -> str:
    """Hash a term the way the guard stores it (normalized, space-joined)."""
    words = _WORD.findall(term.lower())
    return hashlib.sha256((_SALT + " ".join(words)).encode("utf-8")).hexdigest()


def _ngram_hashes(words: list[str]) -> set[str]:
    out: set[str] = set()
    for n in range(1, MAX_NGRAM + 1):
        for i in range(len(words) - n + 1):
            out.add(term_hash(" ".join(words[i:i + n])))
    return out


def _text_ngram_hashes(line: str) -> set[str]:
    """N-gram hashes of a line, tokenized three ways: on non-alphanumerics;
    splitting camelCase/ACRONYMWord; and splitting an ACRONYM off a lowercase
    word glued to it ("ABCchatbots"), so joined words match too."""
    out = _ngram_hashes(_WORD.findall(line.lower()))
    for tokenizer in _CASED_TOKENIZERS:
        out |= _ngram_hashes([w.lower() for w in tokenizer.findall(line)])
    return out


def path_has_term(path: str, hashes: frozenset[str]) -> bool:
    """True when a repo-relative path contains a hashed term."""
    return bool(_text_ngram_hashes(path) & hashes)


def find_term_lines(text: str, hashes: frozenset[str]) -> list[int]:
    """1-based line numbers whose words contain a hashed term."""
    return [
        lineno
        for lineno, line in enumerate(text.splitlines(), start=1)
        if _text_ngram_hashes(line) & hashes
    ]


def _tracked_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=True, capture_output=True,
    ).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def _is_binary(data: bytes) -> bool:
    return b"\0" in data[:8192]


def main(
    argv: list[str] | None = None,
    *,
    hashes: frozenset[str] = CLIENT_TERM_HASHES,
    allowed: tuple[str, ...] = ALLOWED_STRINGS,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path.cwd(),
                    help="git work tree to scan (default: cwd)")
    args = ap.parse_args(argv)

    problems: list[str] = []
    for rel in _tracked_files(args.root):
        if path_has_term(rel, hashes):
            problems.append(f"path {rel}: tracked path contains a client identifier")
        try:
            data = (args.root / rel).read_bytes()
        except (FileNotFoundError, IsADirectoryError):
            continue  # deleted in the work tree, or a submodule
        if _is_binary(data):
            continue
        text = data.decode("utf-8", errors="replace")
        for allowed_string in allowed:
            text = text.replace(allowed_string, "")
        for lineno in find_term_lines(text, hashes):
            problems.append(f"{rel}:{lineno}: line contains a client identifier")

    for problem in problems:
        print(problem)
    if problems:
        # Never print the matched text: CI logs of a public repo are public.
        print(f"\n{len(problems)} client-identifier hit(s). Replace them with "
              "neutral or synthetic text.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
