#!/usr/bin/env python3
"""Print the CLIENT_TERMS_HASHES secret value for a list of client terms.

The client-term guard (tools/check_client_terms.py) reads its salt and term
digests from the CLIENT_TERMS_SALT and CLIENT_TERMS_HASHES repository secrets.
This helper computes the digests with the guard's own normalization.

1. Make a new random salt and store it as the CLIENT_TERMS_SALT secret:

       python3 -c "import secrets; print(secrets.token_hex(32))"

2. Put the terms in a file OUTSIDE the repository, one per line. Matching is
   exact per word n-gram (1-3 words), so list plurals, abbreviations and
   domain stems as separate lines. Blank lines are ignored.

3. Hash them and paste the single output line into CLIENT_TERMS_HASHES:

       python3 tools/client_terms_hash.py < /path/outside/repo/terms.txt

   The salt comes from CLIENT_TERMS_SALT when it is set; otherwise you are
   prompted for it on the terminal without echo. With no terminal, set
   CLIENT_TERMS_SALT: the helper never reads the salt from stdin.

The helper prints only the sorted, comma-separated digests. It never prints a
term or the salt. Delete the terms file when you are done.
"""
from __future__ import annotations

import getpass
import os
import sys
import warnings
from pathlib import Path
from typing import Callable, Mapping, TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_client_terms as guard  # noqa: E402


def prompt_on_terminal(message: str) -> str:
    """Read the salt from the terminal without echo.

    getpass falls back to reading stdin (with only a warning) when there is
    no terminal, which would take the first term as the salt. Raise instead.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(message)


def main(
    *,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
    env: Mapping[str, str] | None = None,
    prompt: Callable[[str], str] = prompt_on_terminal,
) -> int:
    env = os.environ if env is None else env
    salt = guard.salt_from_env(env)
    if not salt:
        try:
            salt = prompt(f"{guard.SALT_ENV} (not echoed): ").strip()
        except getpass.GetPassWarning:
            print(f"error: no terminal to prompt on. Set {guard.SALT_ENV}.",
                  file=stderr)
            return 2
    if not salt:
        print(f"error: no salt. Set {guard.SALT_ENV} or enter it at the prompt.",
              file=stderr)
        return 2

    digests = {
        guard.term_hash(line, salt) for line in stdin if guard.normalize_term(line)
    }
    if not digests:
        print("error: no terms on stdin (one per line).", file=stderr)
        return 2

    print(",".join(sorted(digests)), file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
