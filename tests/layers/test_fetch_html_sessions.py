from __future__ import annotations

import unittest
from unittest.mock import patch

from extractor.layers.sub_layers.entry import fetch_html


class FakeResponse:
    url = "https://www.sec.gov/example.htm"
    status_code = 200
    encoding = "utf-8"
    text = "<html>ok</html>"
    content = b"<html>ok</html>"

    def raise_for_status(self) -> None:
        return None


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.closed = False

    def get(self, url, *, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "timeout": timeout})
        return FakeResponse()

    def close(self) -> None:
        self.closed = True


class FetchHtmlSessionTests(unittest.TestCase):
    def tearDown(self) -> None:
        fetch_html.close_default_http_session()

    def test_download_html_uses_injected_session(self) -> None:
        session = FakeSession()

        html, final_url, status, encoding = fetch_html.download_html(
            "https://www.sec.gov/example.htm",
            timeout=12,
            session=session,
        )

        self.assertEqual("<html>ok</html>", html)
        self.assertEqual("https://www.sec.gov/example.htm", final_url)
        self.assertEqual(200, status)
        self.assertEqual("utf-8", encoding)
        self.assertEqual(1, len(session.calls))
        self.assertEqual("https://www.sec.gov/example.htm", session.calls[0]["url"])
        self.assertEqual(12, session.calls[0]["timeout"])
        self.assertIn("User-Agent", session.calls[0]["headers"])

    def test_default_http_session_is_reused(self) -> None:
        created: list[FakeSession] = []

        def create_session():
            session = FakeSession()
            created.append(session)
            return session

        with patch.object(fetch_html.requests, "Session", side_effect=create_session):
            first = fetch_html.default_http_session()
            second = fetch_html.default_http_session()

        self.assertIs(first, second)
        self.assertEqual(1, len(created))


if __name__ == "__main__":
    unittest.main()
