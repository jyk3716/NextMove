import unittest
from unittest.mock import Mock, patch

from service import sources


class PolicyTests(unittest.TestCase):
    def test_limit_per_host(self):
        url = "https://www.genrank.com/ko-kr/contest"
        first = Mock(status=429)
        first.getheader.return_value = "3600"
        with patch.object(sources, "_cooldowns", {}), patch.object(sources, "HTTPSConnection") as conn, \
                patch.object(sources, "monotonic", return_value=1) as clock:
            conn.return_value.getresponse.side_effect = [first, Mock(status=404), Mock(status=404)]
            with self.assertRaises(sources.Limited) as caught:
                sources.download(url)
            self.assertEqual(sources.problem(caught.exception, "detail", url)["retrySeconds"], 3600)
            with self.assertRaises(sources.Limited):
                sources.download("https://www.genrank.com/robots.txt")
            self.assertEqual(conn.call_count, 1)
            self.assertEqual(sources.download("https://daker.ai/robots.txt"), "")
            clock.return_value = 3601
            self.assertEqual(sources.download("https://www.genrank.com/robots.txt"), "")
        self.assertEqual(sources.retry_delay(None), 3600)
        self.assertEqual(sources.retry_delay("Fri, 31 Dec 1999 23:59:59 GMT"), 60)

    def test_redirect_reports_no_raw_url(self):
        url = "https://openapi.kiwoom.com/robots.txt"
        for link, category in [("/login?key=test", "other_path"), ("https://example.org", "origin"),
                               (url, "loop"), ("/robots.txt?key=test%20", "parameters")]:
            with patch.object(sources, "HTTPSConnection") as conn:
                response = conn.return_value.getresponse.return_value
                response.status = 302
                response.getheader.return_value = link
                with self.assertRaises(sources.PolicyRedirect) as caught:
                    sources.download(url)
                problem = sources.problem(caught.exception, "robots", url)
                self.assertEqual(problem["redirect"], category)
                self.assertNotIn("key=", str(problem))
                self.assertEqual(conn.call_count, 1)
