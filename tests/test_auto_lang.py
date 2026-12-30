import unittest

import sum_yt


class ChooseAutoLangTest(unittest.TestCase):
    def test_same_primary_beats_compatible_manual_and_auto_tracks(self):
        info = {
            "language": "yue-HK",
            "subtitles": {"zh-Hant": []},
            "automatic_captions": {"zh-orig": [], "yue-orig": []},
        }
        self.assertEqual(sum_yt._select_track(info), ("yue-orig", True))
        del info["automatic_captions"]["yue-orig"]
        self.assertEqual(sum_yt._select_track(info), ("zh-Hant", False))
        info["subtitles"] = {}
        info["automatic_captions"] = {"en-orig": [], "zh-orig": []}
        self.assertEqual(sum_yt._select_track(info), ("zh-orig", True))

    def test_compatible_metadata_codes_allow_both_directions(self):
        for a, b in [("zh", "yue"), ("he", "iw"), ("no", "nb")]:
            with self.subTest(a=a, b=b):
                sum_yt._check_track(a, b + "-orig")
                sum_yt._check_track(b, a + "-orig")

    def test_spoken_language_wins_over_unrelated_manual_or_dub_tracks(self):
        info = {
            "language": "en-US",
            "subtitles": {"zh-Hant": [], "live_chat": []},
            "automatic_captions": {"ar-orig": [], "en": []},
        }
        self.assertEqual(sum_yt._select_track(info), ("en", True))
        info["automatic_captions"]["en-orig"] = []
        self.assertEqual(sum_yt._select_track(info), ("en-orig", True))
        info["subtitles"]["en-GB"] = []
        self.assertEqual(sum_yt._select_track(info), ("en-GB", False))

    def test_dubbed_video_uses_declared_language_orig_track(self):
        auto = {k: [] for k in ["ar-orig", "bn-orig", "en-orig", "fr-orig", "ar", "en", "zh-Hant"]}
        self.assertEqual(sum_yt._choose_auto_lang(auto, {"language": "en-US"}), "en-orig")

    def test_single_orig_track_wins_even_without_declared_language(self):
        auto = {k: [] for k in ["ja-orig", "en", "zh-Hant"]}
        self.assertEqual(sum_yt._choose_auto_lang(auto, {}), "ja-orig")

    def test_several_orig_tracks_without_declared_language_follow_preference(self):
        auto = {k: [] for k in ["ar-orig", "en-orig"]}
        self.assertEqual(sum_yt._choose_auto_lang(auto, {}), "en-orig")

    def test_no_orig_track_falls_back_to_declared_language(self):
        auto = {k: [] for k in ["ar", "ja", "fr"]}
        self.assertEqual(sum_yt._choose_auto_lang(auto, {"language": "ja"}), "ja")


if __name__ == "__main__":
    unittest.main()
