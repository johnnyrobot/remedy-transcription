"""The hash helper (tools/client_terms_hash.py).

The helper turns a salt and a list of terms into the CLIENT_TERMS_HASHES
secret value. These tests use a made-up salt and made-up terms.

Run with: python3 -m unittest discover -s tools -p 'test_*.py'
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_client_terms as G  # noqa: E402
import client_terms_hash as H  # noqa: E402

HELPER = Path(__file__).resolve().parent / "client_terms_hash.py"

SALT = "synthetic-helper-salt"
TERMS = ["Zorblax", "Quintar Vell", "QZV"]
DIGEST_LIST = re.compile(r"^[0-9a-f]{64}(,[0-9a-f]{64})*\n$")


def _run(stdin: str, env: dict[str, str], prompt=None) -> tuple[int, str, str]:
    """Run the helper; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()

    def no_prompt(_msg: str = "") -> str:
        raise AssertionError("the helper prompted although the salt was set")

    code = H.main(
        stdin=io.StringIO(stdin),
        stdout=out,
        stderr=err,
        env=env,
        prompt=prompt or no_prompt,
    )
    return code, out.getvalue(), err.getvalue()


class HelperTest(unittest.TestCase):
    def test_output_matches_term_hash_for_each_term(self):
        code, out, _ = _run("\n".join(TERMS) + "\n", {G.SALT_ENV: SALT})
        self.assertEqual(code, 0)
        expected = sorted(G.term_hash(t, SALT) for t in TERMS)
        self.assertEqual(out, ",".join(expected) + "\n")

    def test_digest_is_sha256_of_salt_and_normalized_words(self):
        """An independent check of the storage format, not via term_hash()."""
        code, out, _ = _run("  Quintar-Vell \n", {G.SALT_ENV: SALT})
        self.assertEqual(code, 0)
        expected = hashlib.sha256((SALT + "quintar vell").encode("utf-8")).hexdigest()
        self.assertEqual(out, expected + "\n")

    def test_prints_only_digests_and_never_a_term_or_the_salt(self):
        code, out, err = _run("\n".join(TERMS) + "\n", {G.SALT_ENV: SALT})
        self.assertEqual(code, 0)
        self.assertRegex(out, DIGEST_LIST)
        for term in TERMS:
            for word in term.lower().split():
                self.assertNotIn(word, (out + err).lower())
        self.assertNotIn(SALT, out + err)

    def test_blank_lines_and_duplicates_are_dropped(self):
        code, out, _ = _run("\nZorblax\n\n  \nzorblax\n", {G.SALT_ENV: SALT})
        self.assertEqual(code, 0)
        self.assertEqual(out, G.term_hash("zorblax", SALT) + "\n")

    def test_prompts_for_the_salt_when_it_is_not_in_the_env(self):
        prompts = []

        def prompt(msg: str = "") -> str:
            prompts.append(msg)
            return SALT

        code, out, _ = _run("Zorblax\n", {}, prompt=prompt)
        self.assertEqual(code, 0)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(out, G.term_hash("zorblax", SALT) + "\n")

    def test_salt_is_trimmed_the_same_way_as_the_guard(self):
        code, out, _ = _run("Zorblax\n", {G.SALT_ENV: f"  {SALT}\n"})
        self.assertEqual(code, 0)
        self.assertEqual(out, G.term_hash("zorblax", SALT) + "\n")

    def test_empty_salt_fails(self):
        code, out, err = _run("Zorblax\n", {}, prompt=lambda _msg="": "  ")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn(G.SALT_ENV, err)

    def test_no_terms_fails(self):
        code, out, err = _run("\n  \n", {G.SALT_ENV: SALT})
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("no terms", err)

    def test_refuses_to_read_the_salt_from_stdin_without_a_terminal(self):
        """getpass falls back to stdin when there is no terminal, which would
        take the first term as the salt. The helper must refuse instead."""
        env = {k: v for k, v in os.environ.items() if k != G.SALT_ENV}
        proc = subprocess.run(
            [sys.executable, str(HELPER)],
            input="Zorblax\nQuintar Vell\n",
            capture_output=True,
            text=True,
            env=env,
            start_new_session=True,  # no controlling terminal
            timeout=30,
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn(G.SALT_ENV, proc.stderr)
        self.assertNotIn("zorblax", proc.stderr.lower())

    def test_output_configures_the_guard(self):
        """Pasting the output into CLIENT_TERMS_HASHES makes the guard match."""
        _, out, _ = _run("\n".join(TERMS) + "\n", {G.SALT_ENV: SALT})
        terms = G.load_terms({G.SALT_ENV: SALT, G.HASHES_ENV: out})
        self.assertIsNotNone(terms)
        text = "a ZorblaxGroup note\nneutral\nquintar_vell path\nQZVchatbots\n"
        self.assertEqual(G.find_term_lines(text, terms), [1, 3, 4])


if __name__ == "__main__":
    unittest.main()
