"""The client-term guard (tools/check_client_terms.py).

The guard stores client identifiers only as salted SHA-256 hashes of
normalized word n-grams, so the terms never appear in the public tree. These
tests plant made-up terms (hashed at test time) to prove matching works.

Run with: python3 -m unittest discover -s tools -p 'test_*.py'
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_client_terms as G  # noqa: E402

SYNTHETIC = frozenset({G.term_hash("zorblax"), G.term_hash("quintar vell")})
REPO_ROOT = Path(__file__).resolve().parents[1]

# Keep the temp repos independent of the developer's git config.
HERMETIC_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _run_main(argv, **kwargs) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = G.main(argv, **kwargs)
    return code, out.getvalue()


class MatchingTest(unittest.TestCase):
    def test_single_word_term_is_found_on_its_line(self):
        text = "first line\nsee the Zorblax corpus\nlast line\n"
        self.assertEqual(G.find_term_lines(text, SYNTHETIC), [2])

    def test_multi_word_phrase_matches_across_separators(self):
        text = (
            "Quintar Vell office\n"        # spaces
            "path/quintar_vell/x.pdf\n"    # underscore
            "quintar-vell.example\n"       # hyphen
            "QuintarVell handbook\n"       # camelCase
            "build_zorblax_negatives\n"    # identifier with underscores
            "ZorblaxGroup profile\n"       # camelCase prefix
        )
        self.assertEqual(G.find_term_lines(text, SYNTHETIC), [1, 2, 3, 4, 5, 6])

    def test_partial_words_and_split_phrases_do_not_match(self):
        text = (
            "zorblaxian is a different word\n"
            "quintar alone is not the phrase\n"
            "quintar and vell are separated\n"
        )
        self.assertEqual(G.find_term_lines(text, SYNTHETIC), [])

    def test_plural_needs_its_own_hash(self):
        """Matching is exact per n-gram; the guard hashes plurals separately."""
        self.assertEqual(G.find_term_lines("many zorblaxes here\n", SYNTHETIC), [])

    def test_clean_text_has_no_hits(self):
        self.assertEqual(G.find_term_lines("nothing to see here\n", SYNTHETIC), [])

    def test_path_check_matches_terms_in_directory_and_file_names(self):
        self.assertTrue(G.path_has_term("runbooks/zorblax-notes.md", SYNTHETIC))
        self.assertTrue(G.path_has_term("tests/test_quintar_vell_forms.py", SYNTHETIC))
        self.assertTrue(G.path_has_term("data/ZorblaxCorpus/readme.txt", SYNTHETIC))
        self.assertFalse(G.path_has_term("tests/test_heading_negatives.py", SYNTHETIC))


class AbbreviationTest(unittest.TestCase):
    """An ALL-CAPS abbreviation must match however it is glued to a word."""

    ABBREV = frozenset({G.term_hash("qzv")})

    def test_abbreviation_glued_onto_a_lowercase_word(self):
        self.assertEqual(G.find_term_lines("see QZVchatbots here\n", self.ABBREV), [1])

    def test_abbreviation_glued_onto_a_capitalized_word(self):
        self.assertEqual(G.find_term_lines("see QZVChatbots here\n", self.ABBREV), [1])

    def test_standalone_abbreviation(self):
        self.assertEqual(G.find_term_lines("the QZV team\n", self.ABBREV), [1])

    def test_glued_abbreviation_inside_a_path(self):
        self.assertTrue(G.path_has_term("docs/QZVchatbots/notes.md", self.ABBREV))
        self.assertTrue(G.path_has_term("src/QZVChatbots.ts", self.ABBREV))

    def test_abbreviation_as_the_tail_of_a_longer_capital_run_does_not_match(self):
        self.assertEqual(G.find_term_lines("XQZVchatbots\n", self.ABBREV), [])

    def test_capitalized_word_is_not_split_after_its_capital(self):
        """No new false positives: only a run of 2+ capitals is split off."""
        hashes = frozenset({G.term_hash("orblax")})
        self.assertEqual(G.find_term_lines("Zorblax and ZorblaxGroup\n", hashes), [])

    def test_glued_phrase_still_matches_as_a_bigram(self):
        hashes = frozenset({G.term_hash("qzv chatbots")})
        self.assertEqual(G.find_term_lines("QZVchatbots\n", hashes), [1])


class MainTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        env = mock.patch.dict(
            os.environ,
            {**HERMETIC_GIT_ENV, "XDG_CONFIG_HOME": str(self.tmp / ".xdg")},
        )
        env.start()
        self.addCleanup(env.stop)

    def _git_repo(self, files: dict[str, bytes]) -> Path:
        repo = self.tmp / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        for rel, data in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
        return repo

    def test_passes_on_a_clean_repo(self):
        repo = self._git_repo({"README.txt": b"a neutral readme\n"})
        code, _ = _run_main(["--root", str(repo)], hashes=SYNTHETIC)
        self.assertEqual(code, 0)

    def test_fails_on_planted_term_without_echoing_it(self):
        repo = self._git_repo({
            "src/app.ts": b"const x = 1;\nconst NAME = 'Quintar Vell';\n",
            "docs/zorblax_notes.txt": b"neutral body\n",
        })
        code, out = _run_main(["--root", str(repo)], hashes=SYNTHETIC)
        self.assertEqual(code, 1)
        self.assertIn("src/app.ts:2", out)
        self.assertIn("path docs/zorblax_notes.txt", out)
        # The offending line content never reaches (public) CI logs.
        self.assertNotIn("quintar", out.lower())
        self.assertNotIn("NAME =", out)

    def test_ignores_untracked_and_binary_files(self):
        repo = self._git_repo({
            "fixture.bin": b"\x00\x01binary zorblax payload",
            "README.txt": b"clean\n",
        })
        (repo / "scratch.txt").write_text("zorblax in an untracked file\n")
        code, _ = _run_main(["--root", str(repo)], hashes=SYNTHETIC)
        self.assertEqual(code, 0)

    def test_allowlisted_exact_string_is_ignored(self):
        repo = self._git_repo({"tz.cfg": b"zone = Quintar/Vell_Standard\n"})
        code, _ = _run_main(["--root", str(repo)], hashes=SYNTHETIC)
        self.assertEqual(code, 1)
        code, _ = _run_main(
            ["--root", str(repo)],
            hashes=SYNTHETIC,
            allowed=("Quintar/Vell_Standard",),
        )
        self.assertEqual(code, 0)


class RealListTest(unittest.TestCase):
    def test_real_hash_list_is_well_formed(self):
        self.assertTrue(G.CLIENT_TERM_HASHES)
        for digest in G.CLIENT_TERM_HASHES:
            self.assertRegex(digest, re.compile(r"^[0-9a-f]{64}$"))

    def test_this_repository_has_no_client_terms(self):
        code, out = _run_main(["--root", str(REPO_ROOT)])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
