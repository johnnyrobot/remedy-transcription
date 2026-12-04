#!/usr/bin/env python3
"""Fail when a tracked file or path contains a client identifier.

This repository is public, so the tree must not name a customer. Only client
names, abbreviations and domain stems are guarded; general words describing
who the app is for are intentionally not.

The terms are known only as salted SHA-256 hashes of normalized, lowercased
word n-grams (1-3 words). Neither the salt nor the hashes live in the tree:
the guard reads them from the environment, which CI fills from repository
secrets of the same names:

  CLIENT_TERMS_SALT    the salt, a string
  CLIENT_TERMS_HASHES  lowercase hex SHA-256 digests, comma- or
                       whitespace-separated (tools/client_terms_hash.py
                       prints this value)

Matching is exact per n-gram: a plural needs its own hash. Very common words
that would produce unavoidable false positives are left out and handled by
review instead.

When either value is missing the guard exits 0 with a notice, unless
CLIENT_TERMS_REQUIRED=1, when it fails (exit 2). CI sets that flag on pushes
to main and on same-repo, non-Dependabot pull requests. Malformed digests
always fail (exit 2). Hits exit 1. Output names files and line numbers only,
never a matched term, the salt or a digest.

Run from the repo root, with both values set to scan:
  python3 tools/check_client_terms.py
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

MAX_NGRAM = 3

# The guard's configuration comes from these environment variables (in CI, the
# repository secrets of the same names). Never print their values.
SALT_ENV = "CLIENT_TERMS_SALT"
HASHES_ENV = "CLIENT_TERMS_HASHES"
# Set to "1" by CI where the secrets must exist (push to main, same-repo
# non-Dependabot PRs). Without it, missing values skip the guard with a notice.
REQUIRED_ENV = "CLIENT_TERMS_REQUIRED"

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


@dataclass(frozen=True)
class TermSet:
    """The salt and the salted term digests the guard matches against."""

    salt: str
    hashes: frozenset[str]

    def matches(self, text: str) -> bool:
        """True when a line or path contains one of the hashed terms."""
        return bool(_text_ngram_hashes(text, self.salt) & self.hashes)


def normalize_term(term: str) -> str:
    """A term's lowercased alphanumeric words, space-joined."""
    return " ".join(_WORD.findall(term.lower()))


def term_hash(term: str, salt: str) -> str:
    """The digest the guard matches a term by: SHA-256 of salt + normalized term."""
    return hashlib.sha256((salt + normalize_term(term)).encode("utf-8")).hexdigest()


def _ngram_hashes(words: list[str], salt: str) -> set[str]:
    out: set[str] = set()
    for n in range(1, MAX_NGRAM + 1):
        for i in range(len(words) - n + 1):
            out.add(term_hash(" ".join(words[i:i + n]), salt))
    return out


def _text_ngram_hashes(line: str, salt: str) -> set[str]:
    """N-gram hashes of a line, tokenized three ways: on non-alphanumerics;
    splitting camelCase/ACRONYMWord; and splitting an ACRONYM off a lowercase
    word glued to it ("ABCchatbots"), so joined words match too."""
    out = _ngram_hashes(_WORD.findall(line.lower()), salt)
    for tokenizer in _CASED_TOKENIZERS:
        out |= _ngram_hashes([w.lower() for w in tokenizer.findall(line)], salt)
    return out


def path_has_term(path: str, terms: TermSet) -> bool:
    """True when a repo-relative path contains a hashed term."""
    return terms.matches(path)


def find_term_lines(text: str, terms: TermSet) -> list[int]:
    """1-based line numbers whose words contain a hashed term."""
    return [
        lineno
        for lineno, line in enumerate(text.splitlines(), start=1)
        if terms.matches(line)
    ]


class ConfigError(ValueError):
    """The guard's environment configuration is unusable. The message never
    contains a configured value."""


_DIGEST = re.compile(r"[0-9a-f]{64}")
_SEPARATORS = re.compile(r"[\s,]+")


def parse_hashes(raw: str) -> frozenset[str]:
    """Parse comma- or whitespace-separated lowercase hex SHA-256 digests."""
    entries = [e for e in _SEPARATORS.split(raw) if e]
    bad = sum(1 for e in entries if not _DIGEST.fullmatch(e))
    if bad:
        raise ConfigError(
            f"{HASHES_ENV}: {bad} of {len(entries)} entries are not lowercase "
            "hex SHA-256 digests (64 characters of 0-9a-f)."
        )
    return frozenset(entries)


def salt_from_env(env: Mapping[str, str]) -> str:
    """The configured salt, with surrounding whitespace (such as a trailing
    newline pasted into a secret) removed. Empty when unset."""
    return env.get(SALT_ENV, "").strip()


def load_terms(env: Mapping[str, str]) -> TermSet | None:
    """The configured TermSet, or None when either value is missing or empty.

    Raises ConfigError when the digests are malformed."""
    salt = salt_from_env(env)
    hashes = parse_hashes(env.get(HASHES_ENV, ""))
    if not salt or not hashes:
        return None
    return TermSet(salt, hashes)


def _annotate(env: Mapping[str, str], level: str, message: str) -> None:
    """Print a GitHub Actions annotation in CI, or a plain line locally."""
    if env.get("GITHUB_ACTIONS") == "true":
        print(f"::{level} title=Client-term guard::{message}")
    else:
        print(f"client-term guard {level}: {message}")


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
    env: Mapping[str, str] | None = None,
    allowed: tuple[str, ...] = ALLOWED_STRINGS,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path.cwd(),
                    help="git work tree to scan (default: cwd)")
    args = ap.parse_args(argv)
    env = os.environ if env is None else env

    try:
        terms = load_terms(env)
    except ConfigError as err:
        _annotate(env, "error", str(err))
        return 2
    if terms is None:
        if env.get(REQUIRED_ENV) == "1":
            _annotate(env, "error", (
                f"{SALT_ENV} and {HASHES_ENV} must both be set here "
                f"({REQUIRED_ENV}=1). Add them as repository secrets."
            ))
            return 2
        _annotate(env, "notice", (
            f"skipped: {SALT_ENV} and {HASHES_ENV} are not both set. Fork PRs, "
            "Dependabot PRs and local runs have no access to the secrets. "
            "Set both to run the guard."
        ))
        return 0

    problems: list[str] = []
    for rel in _tracked_files(args.root):
        if path_has_term(rel, terms):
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
        for lineno in find_term_lines(text, terms):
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
