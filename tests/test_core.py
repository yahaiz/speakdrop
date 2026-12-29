"""Core unit tests for TinyASR Desktop."""

from __future__ import annotations

import unittest

from app.audio import SAMPLE_RATE, SOUND_PACKS, _build_cue_wav
from app.config import Settings, apply_text_polish, find_model, format_srt, format_txt
from app.hotkeys import format_hotkey_display
from app.i18n import STRINGS, UI_LANGUAGES, is_rtl, tr
from app.ui.pill import _Spring
from app.ui.theme import PILL_STYLES, PILL_STYLE_ORDER
from app.updater import is_newer_version


class TestConfig(unittest.TestCase):
    def test_defaults(self) -> None:
        s = Settings()
        self.assertEqual(s.hotkey, "ctrl+space")
        self.assertEqual(s.recording_mode, "hold")
        self.assertEqual(s.insert_mode, "batch")
        self.assertEqual(s.model_file, "en-fa.tzf")
        self.assertEqual(s.lang, "fa")
        self.assertFalse(s.sound_cues)
        self.assertEqual(s.sound_pack, "wood")
        self.assertEqual(s.sound_volume, 45)

    def test_text_polish_disabled_by_default(self) -> None:
        s = Settings()
        text = "اگر یال ای را به بی وصل کنیم"
        self.assertEqual(apply_text_polish(text, s), text)

    def test_text_polish_enabled(self) -> None:
        s = Settings(
            polish_enabled=True,
            polish_rules=[
                {"from": "یال ای", "to": "یال a"},
                {"from": "به بی وصل", "to": "به b وصل"},
            ],
        )
        text = "اگر یال ای را به بی وصل کنیم"
        self.assertEqual(apply_text_polish(text, s), "اگر یال a را به b وصل کنیم")

    def test_text_polish_disabled_rule_skipped(self) -> None:
        s = Settings(
            polish_enabled=True,
            polish_rules=[
                {"from": "ای", "to": "a", "enabled": False},
                {"from": "بی", "to": "b", "enabled": True, "whole_word": True},
            ],
        )
        self.assertEqual(apply_text_polish("ای و بی", s), "ای و b")

    def test_text_polish_whole_word_safety(self) -> None:
        s = Settings(
            polish_enabled=True,
            polish_rules=[{"from": "ای", "to": "a", "enabled": True, "whole_word": True}],
        )
        self.assertEqual(apply_text_polish("ایران و یال ای", s), "ایران و یال a")

    def test_text_polish_longer_rule_precedence(self) -> None:
        s = Settings(
            polish_enabled=True,
            polish_rules=[
                {"from": "ای", "to": "X", "enabled": True, "whole_word": True},
                {"from": "یال ای", "to": "یال a", "enabled": True, "whole_word": False},
            ],
        )
        self.assertEqual(apply_text_polish("یال ای", s), "یال a")

    def test_find_model_fallback(self) -> None:
        self.assertEqual(find_model("en-fa.tzf")["id"], "en-fa")
        self.assertEqual(find_model("fa.tzf")["id"], "fa")
        self.assertEqual(find_model("missing.tzf")["id"], "en-fa")


class TestI18nAndHotkeys(unittest.TestCase):
    def test_all_ui_languages_have_keys(self) -> None:
        base_keys = set(STRINGS["en"].keys())
        for code in UI_LANGUAGES:
            self.assertIn(code, STRINGS)
            self.assertEqual(set(STRINGS[code].keys()), base_keys, f"Mismatch in {code}")

    def test_rtl_detection(self) -> None:
        self.assertTrue(is_rtl("fa"))
        self.assertTrue(is_rtl("ar"))
        self.assertFalse(is_rtl("en"))
        self.assertFalse(is_rtl("ru"))
        self.assertFalse(is_rtl("de"))

    def test_tr_format(self) -> None:
        self.assertEqual(tr("en", "pill_hold_hint"), "Release")
        self.assertEqual(tr("fa", "pill_hold_hint"), "رها کنید")
        self.assertEqual(format_hotkey_display("ctrl+space"), "Ctrl + Space")


class TestMotionEngine(unittest.TestCase):
    def test_all_styles_have_valid_motion_profile(self) -> None:
        for sid in PILL_STYLE_ORDER:
            style = PILL_STYLES[sid]
            m = style.motion
            self.assertGreater(m.stiffness, 0)
            self.assertGreater(m.damping, 0)
            self.assertGreater(m.breath_speed, 0)
            self.assertIn(m.shimmer_mode, ("sweep", "pulse", "rim", "specular", "minimal"))

    def test_spring_converges_at_60hz_and_120hz(self) -> None:
        for dt, steps in ((1 / 60, 120), (1 / 120, 240)):
            s = _Spring(0.0)
            s.target = 100.0
            for _ in range(steps):
                s.step(dt, 220.0, 24.0)
            self.assertAlmostEqual(s.value, 100.0, delta=0.8)


class TestSoundEngine(unittest.TestCase):
    def test_all_packs_generate_valid_stereo_wav(self) -> None:
        import io
        import wave

        for pack in SOUND_PACKS:
            for kind in ("start", "done", "cancel"):
                wav_bytes = _build_cue_wav(pack, kind, 0.45)
                with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 2)
                    self.assertEqual(wf.getsampwidth(), 2)
                    self.assertEqual(wf.getframerate(), SAMPLE_RATE)
                    self.assertGreater(wf.getnframes(), 100)


class TestExportFormatting(unittest.TestCase):
    def test_format_txt(self) -> None:
        out = format_txt([{"text": "سلام"}, {"text": "خوبی؟"}])
        self.assertEqual(out, "سلام\n\nخوبی؟\n")

    def test_format_srt_with_word_timestamps(self) -> None:
        entry = {
            "text": "سلام چطوری؟ خوبی؟",
            "words": [
                {"text": "سلام", "start": 0.0, "end": 0.5},
                {"text": "چطوری؟", "start": 0.5, "end": 1.2},
                {"text": "خوبی؟", "start": 1.5, "end": 2.2},
            ],
        }
        srt = format_srt(entry)
        self.assertIn("00:00:00,000 --> 00:00:01,200", srt)
        self.assertIn("سلام چطوری؟", srt)
        self.assertIn("00:00:01,500 --> 00:00:02,200", srt)
        self.assertIn("خوبی؟", srt)

    def test_format_srt_fallback_without_words(self) -> None:
        srt = format_srt({"text": "تست ساده"})
        self.assertTrue(srt.startswith("1\n00:00:00,000 --> "))
        self.assertIn("تست ساده", srt)


class TestUpdater(unittest.TestCase):
    def test_is_newer_version(self) -> None:
        self.assertTrue(is_newer_version("1.1.0", "1.0.0"))
        self.assertTrue(is_newer_version("v1.0.1", "1.0.0"))
        self.assertFalse(is_newer_version("1.0.0", "1.0.0"))
        self.assertFalse(is_newer_version("v0.9.9", "1.0.0"))


if __name__ == "__main__":
    unittest.main()
