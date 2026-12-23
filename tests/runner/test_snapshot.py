from difflib import unified_diff
from hashlib import sha256
from unittest import TestCase

from runner.snapshot import apply_patch, validate_files, MIB


def change(old, new, name="src/x.py"):
    return "".join(unified_diff(old.splitlines(True), new.splitlines(True),
                                "a/" + name, "b/" + name, n=1)).encode()


class Snapshot(TestCase):
    def setUp(self):
        self.files = {"src/x.py": b"a\nb\nc\nd\ne\n", "tests/check": b"fixed\n"}
        self.diff = change(self.files["src/x.py"].decode(), "A\nb\nc\nd\nE\n")

    def apply(self, diff, **options):
        meta = dict(selected={"src/x.py"}, revision="a"*40, base_sha="a"*40,
                    digest=sha256(diff).hexdigest())
        return apply_patch(self.files, diff, **(meta | options))

    def test_exact_copy(self):
        before = self.files.copy()
        result = self.apply(self.diff)
        self.assertEqual(result["src/x.py"], b"A\nb\nc\nd\nE\n")
        self.assertEqual(self.files, before)
        self.assertEqual(result["tests/check"], before["tests/check"])
        self.assertEqual(self.apply(change("a\nb\nc\nd\ne\n", ""))["src/x.py"], b"")
        self.files["src/x.py"] = b""
        self.assertEqual(self.apply(change("", "one\n"))["src/x.py"], b"one\n")

    def test_reject_unsafe_manifest(self):
        for name in ["../x", "/x", "C:x", "a\\b", "a//b", "a/./b", ".git/config",
                     "nul.txt", "a.", "AUX", "a:b", "a\x00", "x\n"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_files({name: b""})
        for files in [b"archive", {"x": {"symlink": "y"}}, {"a": b"", "A": b""},
                      {"a": b"", "A/b": b""}, {"a": b"x"*(MIB+1)},
                      {str(i): b"" for i in range(513)}, dict.fromkeys("123456789", b"x"*MIB)]:
            with self.assertRaises(ValueError):
                validate_files(files)

    def test_reject_untrusted_patch(self):
        for opts in [dict(base_sha="b"*40), dict(digest="0"*64), dict(selected=set())]:
            with self.assertRaises(ValueError):
                self.apply(self.diff, **opts)
        for diff in [self.diff[:-1], self.diff*2, self.diff.replace(b"b/src", b"b/../src"),
                     self.diff.replace(b"-a\n", b"-z\n"), self.diff.replace(b"@@", b"!!"),
                     self.diff.replace(b"+1,", b"+0,"), self.diff + b"--- a/src/x.py\n",
                     change("fixed\n", "bad\n", "tests/check"), b"x"*(MIB+1)]:
            with self.assertRaises(ValueError):
                self.apply(diff)

    def test_patch_without_final_newline(self):
        self.files["src/x.py"] = b"a\r\nb"
        diff = (b"--- a/src/x.py\n+++ b/src/x.py\n@@ -1,2 +1,2 @@\n a\r\n"
                b"-b\n\\ No newline at end of file\n+c\n\\ No newline at end of file\n")
        self.assertEqual(self.apply(diff)["src/x.py"], b"a\r\nc")
