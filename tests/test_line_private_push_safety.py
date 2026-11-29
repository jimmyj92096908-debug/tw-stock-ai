import unittest
from unittest.mock import Mock, patch
import requests

from src.line_push_safety import private_recipients, check_free_quota, safe_push

OWNER = "U" + "a" * 32

def response(code=200, data=None, headers=None):
    r = Mock(status_code=code, headers=headers or {})
    r.json.return_value = data
    return r


class PrivateLineSafety(unittest.TestCase):
    def test_only_owner(self):
        self.assertEqual(private_recipients(["U-other", OWNER, OWNER], OWNER), [OWNER])
        for owner in ("", "U-other", "U" + "b"*32):
            with self.assertRaises(RuntimeError):
                private_recipients([OWNER], owner)

    @patch("src.line_push_safety.requests.get")
    def test_quota(self, get):
        get.side_effect = [response(data={"type":"limited","value":200}),
                           response(data={"totalUsage":179})]
        self.assertEqual(check_free_quota("dummy"), 21)
        self.assertTrue(all(c.kwargs["allow_redirects"] is False for c in get.call_args_list))

    @patch("src.line_push_safety.requests.get")
    def test_quota_blocks_unlimited_invalid_or_exhausted(self, get):
        for quota, usage in [({"type":"none"},0), ({"type":"limited","value":3000},0),
                              ({"type":"limited","value":200},180),
                              ({"type":"limited","value":200},True),
                              ({"type":"limited","value":200},-1)]:
            get.side_effect = [response(data=quota), response(data={"totalUsage":usage})]
            with self.assertRaises(RuntimeError):
                check_free_quota("dummy")

    @patch("src.line_push_safety.requests.get")
    def test_quota_redirect_blocks(self, get):
        get.return_value = response(302)
        with self.assertRaises(RuntimeError):
            check_free_quota("dummy")
        self.assertEqual(get.call_count, 1)

    @patch("src.line_push_safety.time.sleep")
    @patch("src.line_push_safety.requests.post")
    def test_retry_same_request(self, post, sleep):
        post.side_effect = [requests.Timeout(), response(409, headers={"x-line-accepted-request-id":"mock"})]
        self.assertEqual(safe_push("dummy", OWNER, "report").status_code, 200)
        a, b = post.call_args_list
        self.assertEqual(a.kwargs, b.kwargs)
        self.assertFalse(a.kwargs["allow_redirects"])
        self.assertTrue(a.kwargs["headers"]["X-Line-Retry-Key"])
        sleep.assert_called_once()

    @patch("src.line_push_safety.requests.post")
    def test_no_retry_429_or_redirect_or_unproven_conflict(self, post):
        for code in (429, 302, 409, 401, 400):
            post.reset_mock()
            post.return_value = response(code)
            self.assertEqual(safe_push("dummy", OWNER, "report").status_code, code)
            self.assertEqual(post.call_count, 1)

    @patch("src.line_push_safety.time.sleep")
    @patch("src.line_push_safety.requests.post")
    def test_two_timeouts_fail_closed(self, post, sleep):
        post.side_effect = requests.Timeout("private detail")
        with self.assertRaisesRegex(RuntimeError, "uncertain"):
            safe_push("dummy", OWNER, "report")
        self.assertEqual(post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
