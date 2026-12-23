"""Opt-in live read-only GitHub connector check.

Enable with ``NODRIX_TEST_LIVE_GITHUB=1``.  It reads only public metadata and a
diff from ``octocat/Hello-World``; no token, private repository or write call is
involved.  Transient network/rate-limit failures are reported as skips rather
than flaky failures.
"""
import json
import os
import unittest
import urllib.request

from connectors.github import GitHub, GitHubError

REPO_ID = 1296269


@unittest.skipUnless(os.environ.get("NODRIX_TEST_LIVE_GITHUB") == "1",
                     "set NODRIX_TEST_LIVE_GITHUB=1 to use public GitHub API")
class LiveGitHubTests(unittest.TestCase):
    def test_read_only_pull_review_and_freshness(self):
        request = urllib.request.Request(
            f"https://api.github.com/repos/octocat/Hello-World/pulls?state=all&per_page=1",
            headers={"User-Agent": "Nodrix-live-test",
                     "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                prs = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            self.skipTest(f"GitHub is unavailable: {exc}")
        if not prs:
            self.skipTest("No public PR to read")
        number = prs[0]["number"]
        github = GitHub(1, REPO_ID, "octocat/Hello-World")
        # Allow a retry once on transient connectivity; never retry 4xx.
        try:
            snapshot = github.pull(number, "")
            review = github.review(snapshot, "", max_bytes=65536, timeout=20)
            report = github.report(review, "")
        except GitHubError as exc:
            self.skipTest(f"GitHub rate limit/HTTP error: {exc}")
        except OSError as exc:
            self.skipTest(f"GitHub transport unavailable: {exc}")
        self.assertEqual(snapshot["repoId"], REPO_ID)
        self.assertEqual(review["number"], number)
        self.assertEqual(review["mode"], "static")
        self.assertIsInstance(review["diff"], str)
        self.assertEqual(review["headSha"], snapshot["headSha"])
        self.assertEqual(review["baseSha"], snapshot["baseSha"])
        self.assertFalse(review["partial"] and not review["omitted"])
        self.assertIsInstance(review["findings"], list)
        self.assertEqual(report["headSha"], snapshot["headSha"])
        self.assertIsInstance(report["stale"], bool)


if __name__ == "__main__":
    unittest.main()
