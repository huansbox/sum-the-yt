import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sum_yt


URL = "https://youtu.be/og8Y2wjBgyE"
INFO = {"id": "og8Y2wjBgyE", "language": "en-US", "title": "Demo"}
ARABIC = "هذا نص باللغة العربية لاختبار لغة الترجمة في مقطع الفيديو " * 12
SUMMARY = "# Demo\n\n- 影片 ID：og8Y2wjBgyE\n"


class LanguageTests(unittest.TestCase):
    def test_only_confident_script_conflicts_fail(self):
        for language, text in [
            ("en", "這是一個簡單的字幕測試" * 10),
            ("zh", "字" * 5 + "hello" * 19),
            ("fr", "Пример текста " * 10),
            ("zh-Hant", "some English words " * 10),
        ]:
            with self.subTest(language=language):
                with self.assertRaisesRegex(RuntimeError, "TRANSCRIPT_LANGUAGE_MISMATCH"):
                    sum_yt._check_language(text, language)
        for language, text in [
            ("zh-Hant", "字" * 20 + "hello" * 16),
            ("ja", "語" * 6 + "a" * 94),
            ("ar", ARABIC), ("en", ARABIC[:50]), ("en", ARABIC + "hello" * 100),
            ("ja", "漢字" * 100), ("ko", "漢字" * 100), ("und", ARABIC), (None, ARABIC),
        ]:
            with self.subTest(language=language):
                sum_yt._check_language(text, language)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "unknown-date" / "demo"
        self.access = self.start_mock("sum_yt.probe_access", return_value=(INFO.copy(), None))
        self.summarize = self.start_mock("sum_yt.summarize_with_claude", return_value="摘要")
        self.download = self.start_mock("yt_dlp.YoutubeDL.YoutubeDL.download")
        self.start_mock("sum_yt.load_dotenv")

    def start_mock(self, name, **kwargs):
        mock = patch(name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def cli(self, *flags):
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()
        argv = ["sum-yt", "--videos-dir", str(self.root), "--no-whisper", *flags, URL]
        with (
            patch("sys.argv", argv),
            contextlib.redirect_stdout(self.stdout),
            contextlib.redirect_stderr(self.stderr),
        ):
            return sum_yt.main()

    def test_legacy_summary_id_cache_rejects_wrong_script_before_skip(self):
        out = self.root / "old-date" / "old-title"
        out.mkdir(parents=True)
        (out / "summary.md").write_text(SUMMARY, encoding="utf-8")
        (out / "transcript.txt").write_text(ARABIC, encoding="utf-8")
        (out / "subtitle.srt").write_text(ARABIC, encoding="utf-8")
        before = {p.name: p.read_bytes() for p in out.iterdir()}

        self.assertEqual(self.cli("--transcript-only"), 1)
        self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)
        self.download.assert_not_called()
        self.summarize.assert_not_called()

    def test_mixed_japanese_script_conflicts_with_english_but_not_japanese(self):
        text = "今日は日本語の字幕を使ってプログラミングを学びます。" * 8
        self.out.mkdir(parents=True)
        (self.out / "summary.md").write_text(SUMMARY, encoding="utf-8")
        (self.out / "transcript.txt").write_text(text, encoding="utf-8")
        (self.out / "subtitle.srt").write_text(text, encoding="utf-8")
        self.assertEqual(self.cli("--transcript-only"), 1)
        self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.access.return_value[0]["language"] = "ja-JP"
        self.assertEqual(self.cli("--transcript-only"), 0)
        self.download.assert_not_called()
        self.summarize.assert_not_called()

    def test_explicit_latin_script_on_video_or_track_allows_romanization(self):
        self.start_mock("sum_yt.fetch_subtitles", return_value="Kyou wa nihongo no jimaku " * 10)
        for language, track in [("ja", "ja-Latn-orig"), ("ja-Latn", "ja-orig")]:
            with self.subTest(language=language, track=track):
                self.access.return_value[0].update(language=language, automatic_captions={track: []})
                self.assertEqual(self.cli("--force", "--transcript-only"), 0)
                self.assertEqual(self.cli("--transcript-only"), 0)

    def test_explicit_wrong_track_blocks_both_skip_paths_even_for_short_text(self):
        self.out.mkdir(parents=True)
        metadata = self.out / "metadata.json"
        original = json.dumps({"id": INFO["id"], "subtitleLanguage": "ar-orig"})
        metadata.write_text(original, encoding="utf-8")
        (self.out / "summary.md").write_text(SUMMARY, encoding="utf-8")
        (self.out / "transcript.txt").write_text("hello", encoding="utf-8")
        (self.out / "subtitle.srt").write_text("hello", encoding="utf-8")
        for flags in [(), ("--transcript-only",)]:
            with self.subTest(flags=flags):
                self.assertEqual(self.cli(*flags), 1)
                self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
                self.assertEqual(metadata.read_text(encoding="utf-8"), original)
        self.download.assert_not_called()
        self.summarize.assert_not_called()

    def test_force_does_not_replace_good_files_or_summarize_mislabeled_text(self):
        self.out.mkdir(parents=True)
        original = self.out / "transcript.txt"
        original.write_text("hello", encoding="utf-8")
        self.start_mock("sum_yt.fetch_subtitles", return_value=ARABIC)
        for flags in [(), ("--transcript-only",)]:
            with self.subTest(flags=flags):
                self.assertEqual(self.cli(*flags, "--force"), 1)
                self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
                self.assertEqual(original.read_text(encoding="utf-8"), "hello")
                self.assertEqual(list(self.out.iterdir()), [original])
        self.summarize.assert_not_called()

    def test_actual_track_persists_across_normal_download_and_cache_hit(self):
        self.access.return_value[0]["automatic_captions"] = {"en-orig": [], "ar-orig": []}

        def download(ydl, urls):
            self.assertEqual(ydl.params["subtitleslangs"], ["en-orig"])
            path = Path(ydl.params["outtmpl"]["default"]).parent / "og8Y2wjBgyE.en-orig.vtt"
            path.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhello\n", encoding="utf-8")

        with patch("yt_dlp.YoutubeDL.YoutubeDL.download", download):
            self.assertEqual(self.cli(), 0, self.stderr.getvalue())
        self.access.return_value[0]["automatic_captions"] = {"en-GB": []}
        for flags in [(), ("--transcript-only",)]:
            self.assertEqual(self.cli(*flags), 0, self.stderr.getvalue())
            metadata = json.loads((self.out / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata.get("language"), "en-US")
            self.assertEqual(metadata.get("subtitleLanguage"), "en-orig")
        self.download.assert_not_called()
        self.summarize.assert_called_once()

    def test_only_conflicting_track_never_downloads_or_calls_a_model(self):
        for kind in ["subtitles", "automatic_captions"]:
            with self.subTest(kind=kind):
                self.access.return_value = ({**INFO, kind: {"ar-orig": []}}, None)
                self.assertEqual(self.cli(), 1)
                self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.download.assert_not_called()
        self.summarize.assert_not_called()

    def test_unexpected_download_is_not_labeled_as_the_requested_language(self):
        self.access.return_value[0]["automatic_captions"] = {"en-orig": []}

        def download(ydl, urls):
            path = Path(ydl.params["outtmpl"]["default"]).parent / "og8Y2wjBgyE.ar-orig.srt"
            path.write_text("1\n00:00:00,000 --> 00:00:01,000\nمرحبا\n", encoding="utf-8")

        with patch("yt_dlp.YoutubeDL.YoutubeDL.download", download):
            self.assertEqual(self.cli(), 1)
        self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.assertFalse(self.out.exists())
        self.summarize.assert_not_called()

    def test_known_video_language_still_protects_forced_refresh_if_probe_omits_it(self):
        self.out.mkdir(parents=True)
        (self.out / "metadata.json").write_text(json.dumps(INFO), encoding="utf-8")
        self.access.return_value[0].pop("language")
        self.start_mock("sum_yt.fetch_subtitles", return_value=ARABIC)
        self.assertEqual(self.cli("--force"), 1)
        self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.summarize.assert_not_called()

    def test_replacing_transcript_cannot_make_an_old_summary_current(self):
        self.out.mkdir(parents=True)
        summary = self.out / "summary.md"
        transcript = self.out / "transcript.txt"
        fetch = self.start_mock("sum_yt.fetch_subtitles", return_value="corrected text")
        for mode in ["transcript-only", "model failure"]:
            with self.subTest(mode=mode):
                summary.write_text(SUMMARY, encoding="utf-8")
                transcript.write_text(ARABIC, encoding="utf-8")
                if mode == "model failure":
                    self.summarize.side_effect = RuntimeError("model failed")
                    self.assertEqual(self.cli("--force"), 1)
                    self.summarize.side_effect = None
                else:
                    self.assertEqual(self.cli("--force", "--transcript-only"), 0)
                self.assertEqual(transcript.read_text(encoding="utf-8"), "corrected text\n")
                self.assertEqual(summary.read_text(encoding="utf-8"), SUMMARY)
                self.assertEqual(self.cli("--transcript-only"), 0)
                self.summarize.reset_mock()
                fetch.reset_mock()
                self.assertEqual(self.cli(), 0)
                self.summarize.assert_called_once()
                self.assertIn("摘要", summary.read_text(encoding="utf-8"))
                self.assertEqual(self.cli(), 0)
                self.summarize.assert_called_once()
                fetch.assert_not_called()

    def test_refreshing_unchanged_text_keeps_existing_summary_reusable(self):
        self.out.mkdir(parents=True)
        summary = self.out / "summary.md"
        summary.write_text(SUMMARY, encoding="utf-8")
        (self.out / "transcript.txt").write_text("same text\n", encoding="utf-8")
        self.start_mock("sum_yt.fetch_subtitles", return_value="same text")
        self.assertEqual(self.cli("--force", "--transcript-only"), 0)
        self.assertEqual(self.cli(), 0)
        self.assertEqual(summary.read_text(encoding="utf-8"), SUMMARY)
        self.summarize.assert_not_called()

    def test_whisper_and_legacy_cache_do_not_invent_a_downloaded_track(self):
        self.access.return_value[0]["automatic_captions"] = {"en-orig": []}
        self.start_mock("sum_yt.fetch_subtitles", return_value=None)
        transcribe = self.start_mock("sum_yt.transcribe_with_whisper", return_value="hello")
        with patch.dict("os.environ", {"SUMYT_NO_WHISPER": "0"}), patch(
            "sys.argv", ["sum-yt", "--videos-dir", str(self.root), "--transcript-only", URL]
        ):
            self.assertEqual(sum_yt.main(), 0)
        transcribe.assert_called_once()
        self.assertEqual(self.cli("--transcript-only"), 0)
        metadata = json.loads((self.out / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["language"], "en-US")
        self.assertNotIn("subtitleLanguage", metadata)

    def test_summary_skip_also_checks_raw_transcript_and_srt_independently(self):
        self.out.mkdir(parents=True)
        (self.out / "summary.md").write_text(SUMMARY, encoding="utf-8")
        for bad in ["transcript.txt", "subtitle.srt"]:
            with self.subTest(bad=bad):
                for name in ["transcript.txt", "subtitle.srt"]:
                    body = "مرحبا\n" * 40 if name == "transcript.txt" else ARABIC
                    (self.out / name).write_text(body if name == bad else "hello", encoding="utf-8")
                self.assertEqual(self.cli(), 1)
                self.assertIn("TRANSCRIPT_LANGUAGE_MISMATCH", self.stderr.getvalue())
        self.download.assert_not_called()
        self.summarize.assert_not_called()

    def test_read_only_language_probe(self):
        for lang in ["en-US", None, "mul", "und"]:
            with self.subTest(lang=lang):
                self.access.return_value = ({**INFO, "language": lang}, None)
                self.assertEqual(self.cli("--cookies-from-browser", "firefox", "--probe-language"), 0)
                self.access.assert_called_with(URL, "firefox")
                expected = {"id": INFO["id"], "language": lang if lang == "en-US" else None}
                self.assertEqual(
                    self.stdout.getvalue(),
                    "TRANSCRIPT_LANGUAGE_JSON=" + json.dumps(expected, separators=(",", ":")) + "\n",
                )
        self.summarize.assert_not_called()
        self.download.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_probe_does_not_claim_success_for_access_error_or_bad_id(self):
        self.access.side_effect = [RuntimeError("network"), ({}, None), ({"id": "bad"}, None)]
        for case in ["network", "missing id", "invalid id"]:
            with self.subTest(case=case):
                self.assertEqual(self.cli("--probe-language"), 1)
                self.assertEqual(self.stdout.getvalue(), "")
        self.assertEqual(list(self.root.iterdir()), [])
