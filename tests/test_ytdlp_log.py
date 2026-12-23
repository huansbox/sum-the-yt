import contextlib
import io
import unittest
from unittest.mock import patch

import yt_dlp

import sum_yt


class YtDlpLogTests(unittest.TestCase):
    def test_warning_during_probe_reaches_the_log(self):
        def extract_info(ydl, url, download):
            ydl.report_warning("Sign in to confirm you're not a bot")
            ydl.to_screen("progress noise")
            return {"id": "test"}

        stderr = io.StringIO()
        with (
            patch.object(yt_dlp.YoutubeDL, "extract_info", extract_info),
            contextlib.redirect_stderr(stderr),
        ):
            sum_yt.probe("https://www.youtube.com/watch?v=test", None)

        self.assertIn("Sign in to confirm you're not a bot", stderr.getvalue())
        self.assertNotIn("progress noise", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
