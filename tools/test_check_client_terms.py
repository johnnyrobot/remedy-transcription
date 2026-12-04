"""The client-term guard (tools/check_client_terms.py).

The guard reads a salt and salted SHA-256 hashes of normalized word n-grams
from the environment, so neither the terms nor their hashes live in the public
tree. These tests use a made-up salt and made-up terms, hashed at test time.

Run with: python3 -m unittest discover -s tools -p 'test_*.py'
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_client_terms as G  # noqa: E402

SALT = "synthetic-test-salt"
SYNTHETIC = G.TermSet(
    SALT, frozenset({G.term_hash("zorblax", SALT), G.term_hash("quintar vell", SALT)})
)
# The guard's configuration as CI passes it: comma-separated digests.
ENV = {
    G.SALT_ENV: SALT,
    G.HASHES_ENV: ",".join(sorted(SYNTHETIC.hashes)),
}

# Keep the temp repos independent of the developer's git config.
HERMETIC_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _run_main(argv, env=ENV, **kwargs) -> tuple[int, str]:
    """Run the guard with an explicit environment; return (exit code, output)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = G.main(argv, env=env, **kwargs)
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

    ABBREV = G.TermSet(SALT, frozenset({G.term_hash("qzv", SALT)}))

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
        hashes = G.TermSet(SALT, frozenset({G.term_hash("orblax", SALT)}))
        self.assertEqual(G.find_term_lines("Zorblax and ZorblaxGroup\n", hashes), [])

    def test_glued_phrase_still_matches_as_a_bigram(self):
        hashes = G.TermSet(SALT, frozenset({G.term_hash("qzv chatbots", SALT)}))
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
        code, _ = _run_main(["--root", str(repo)])
        self.assertEqual(code, 0)

    def test_required_flag_with_both_values_runs_the_scan(self):
        repo = self._git_repo({"a.txt": b"zorblax\n"})
        code, out = _run_main(["--root", str(repo)], env={**ENV, G.REQUIRED_ENV: "1"})
        self.assertEqual(code, 1, out)
        self.assertIn("a.txt:1", out)

    def test_whitespace_separated_digests_are_accepted(self):
        repo = self._git_repo({"notes.txt": b"zorblax\n"})
        env = {**ENV, G.HASHES_ENV: "\n  ".join(sorted(SYNTHETIC.hashes)) + "\n"}
        code, out = _run_main(["--root", str(repo)], env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("notes.txt:1", out)

    def test_fails_on_planted_term_without_echoing_it(self):
        repo = self._git_repo({
            "src/app.ts": b"const x = 1;\nconst NAME = 'Quintar Vell';\n",
            "docs/zorblax_notes.txt": b"neutral body\n",
        })
        code, out = _run_main(["--root", str(repo)])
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
        code, _ = _run_main(["--root", str(repo)])
        self.assertEqual(code, 0)

    def test_allowlisted_exact_string_is_ignored(self):
        repo = self._git_repo({"tz.cfg": b"zone = Quintar/Vell_Standard\n"})
        code, _ = _run_main(["--root", str(repo)])
        self.assertEqual(code, 1)
        code, _ = _run_main(["--root", str(repo)], allowed=("Quintar/Vell_Standard",))
        self.assertEqual(code, 0)


class ConfigTest(unittest.TestCase):
    """How the guard treats missing and malformed configuration."""

    GOOD = sorted(SYNTHETIC.hashes)[0]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        # main() checks configuration before it reads any files.
        self.argv = ["--root", self._tmp.name]

    def test_malformed_digests_fail_without_echoing_them(self):
        malformed = [
            "not-a-digest-quintar",           # not hex
            self.GOOD.upper(),                # uppercase hex
            self.GOOD[:-1],                   # too short
            self.GOOD + "0",                  # too long
            "g" + self.GOOD[1:],              # non-hex character
        ]
        for index, entry in enumerate(malformed):
            with self.subTest(index=index):
                env = {**ENV, G.HASHES_ENV: f"{self.GOOD},{entry}"}
                code, out = _run_main(self.argv, env=env)
                self.assertEqual(code, 2)
                self.assertIn(G.HASHES_ENV, out)
                self.assertIn("1 of 2", out)
                self.assertNotIn(entry, out)
                self.assertNotIn(entry.lower(), out.lower())
                self.assertNotIn(self.GOOD, out)
                self.assertNotIn(SALT, out)

    MISSING = {
        "both unset": {},
        "both empty": {G.SALT_ENV: "", G.HASHES_ENV: ""},
        "only the salt": {G.SALT_ENV: SALT},
        "only the digests": {G.HASHES_ENV: ENV[G.HASHES_ENV]},
        "blank values": {G.SALT_ENV: "  \n", G.HASHES_ENV: " , \n"},
    }

    def test_missing_values_fail_closed_when_required(self):
        for case, missing in self.MISSING.items():
            for actions in (False, True):
                with self.subTest(case=case, actions=actions):
                    env = {**missing, G.REQUIRED_ENV: "1"}
                    if actions:
                        env["GITHUB_ACTIONS"] = "true"
                    code, out = _run_main(self.argv, env=env)
                    self.assertEqual(code, 2)
                    self.assertIn(G.SALT_ENV, out)
                    self.assertIn(G.HASHES_ENV, out)
                    self.assertNotIn(SALT, out)
                    if actions:
                        self.assertTrue(out.startswith("::error "), out)

    def test_missing_values_skip_with_a_notice_when_not_required(self):
        for case, missing in self.MISSING.items():
            for required in (None, "", "0"):
                with self.subTest(case=case, required=required):
                    env = dict(missing)
                    if required is not None:
                        env[G.REQUIRED_ENV] = required
                    code, out = _run_main(self.argv, env=env)
                    self.assertEqual(code, 0)
                    self.assertIn("skipped", out)
                    self.assertIn(G.SALT_ENV, out)
                    self.assertIn(G.HASHES_ENV, out)
                    self.assertNotIn(SALT, out)

    def test_skip_notice_is_a_github_annotation_in_actions(self):
        code, out = _run_main(self.argv, env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("::notice "), out)
        self.assertIn("skipped", out)

    def test_malformed_digests_fail_even_when_not_required(self):
        env = {G.SALT_ENV: SALT, G.HASHES_ENV: "nope"}
        code, _ = _run_main(self.argv, env=env)
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
