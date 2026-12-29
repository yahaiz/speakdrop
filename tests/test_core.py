"""Core unit tests for TinyASR Desktop."""

from __future__ import annotations

import unittest

from app.audio import SAMPLE_RATE, SOUND_PACKS, _build_cue_wav
from app.config import Settings, apply_text_polish, find_model, format_srt, format_txt, format_vtt, group_word_segments
from app.hotkeys import format_hotkey_display
from app.i18n import STRINGS, UI_LANGUAGES, is_rtl, tr
from app.ui.pill import _Spring
from app.ui.theme import PILL_STYLES, PILL_STYLE_ORDER
from app.downloader import is_safe_model_name
from app.file_transcribe import decode_wav_to_pcm16k, get_ffmpeg_status
from app.model_catalog import get_merged_models, parse_github_models_payload, save_cached_catalog
from app.server import LocalAssetServer
from app.updater import extract_sha256_digest, find_setup_asset, is_newer_version, verify_sha256


class TestConfig(unittest.TestCase):
    def test_defaults(self) -> None:
        s = Settings()
        self.assertEqual(s.hotkey, "ctrl+space")
        self.assertEqual(s.recording_mode, "hold")
        self.assertEqual(s.model_file, "en-fa.tzf")
        self.assertEqual(s.lang, "fa")
        self.assertEqual(s.ui_mode, "simple")
        self.assertFalse(s.onboarding_done)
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

    def test_text_polish_backslash_safe(self) -> None:
        s = Settings(
            polish_enabled=True,
            polish_rules=[{"from": "path", "to": r"C:\1\test", "enabled": True, "whole_word": True}],
        )
        self.assertEqual(apply_text_polish("open path now", s), r"open C:\1\test now")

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

    def test_all_pill_motions_present_and_valid(self) -> None:
        from app.ui.theme import PILL_MOTIONS, PILL_MOTION_ORDER, resolve_pill_motion

        self.assertEqual(Settings().pill_motion, "bloom")
        self.assertEqual(PILL_MOTION_ORDER, ["bloom", "aurora", "eq", "prism", "morph"])
        for mid in PILL_MOTION_ORDER:
            self.assertIn(mid, PILL_MOTIONS)
            self.assertEqual(resolve_pill_motion(mid), mid)
            self.assertGreater(float(PILL_MOTIONS[mid]["k"]), 0.0)
        self.assertEqual(resolve_pill_motion("unknown"), "bloom")

    def test_all_pill_transitions_present_and_valid(self) -> None:
        from app.ui.theme import (
            PILL_TRANSITIONS,
            PILL_TRANSITION_ORDER,
            resolve_pill_transition,
        )

        self.assertEqual(Settings().pill_transition, "droplet")
        self.assertFalse(Settings().pill_edge_attach)
        self.assertTrue(Settings().pill_respect_taskbar)
        self.assertEqual(
            PILL_TRANSITION_ORDER,
            ["silk", "droplet", "shutter", "carry", "focus"],
        )
        for tid in PILL_TRANSITION_ORDER:
            self.assertIn(tid, PILL_TRANSITIONS)
            self.assertEqual(resolve_pill_transition(tid), tid)
            self.assertGreater(float(PILL_TRANSITIONS[tid]["col_rate"]), 0.0)
        self.assertEqual(resolve_pill_transition("nope"), "droplet")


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

    def test_format_vtt_and_segment_grouping(self) -> None:
        entry = {
            "text": "سلام دنیا. خوبی؟",
            "words": [
                {"text": "سلام", "start": 0.0, "end": 0.4},
                {"text": "دنیا.", "start": 0.4, "end": 0.9},
                {"text": "خوبی؟", "start": 1.1, "end": 1.6},
            ],
        }
        segs = group_word_segments(entry["words"], entry["text"])
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0]["text"], "سلام دنیا.")
        self.assertEqual(segs[1]["text"], "خوبی؟")
        vtt = format_vtt(entry)
        self.assertTrue(vtt.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:00.000 --> 00:00:00.900", vtt)
        self.assertIn("00:00:01.100 --> 00:00:01.600", vtt)

    def test_ffmpeg_status_shape(self) -> None:
        st = get_ffmpeg_status()
        self.assertIn("available", st)
        self.assertIsInstance(st["available"], bool)


class TestModelCatalog(unittest.TestCase):
    def test_parse_github_models_payload_and_merge(self) -> None:
        import tempfile
        from pathlib import Path

        raw = [
            {"name": "tr-az.tzf.gz", "size": 31 * 1024 * 1024},
            {"name": "ar.tzf.gz", "size": 29 * 1024 * 1024},
            {"name": "silero_vad.onnx.gz", "size": 1800000},
            {"name": "en-fa.tzf.gz", "size": 30000000},
        ]
        parsed = parse_github_models_payload(raw)
        ids = [m["id"] for m in parsed]
        self.assertEqual(ids, ["ar", "en-fa", "tr-az"])
        self.assertEqual(parsed[2]["langs"], ["tr", "az"])
        self.assertEqual(parsed[2]["display_label"], "Turkish / Azerbaijani (tr-az)")

        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "catalog.json"
            save_cached_catalog(parsed, cache)
            merged = get_merged_models(cache)
            files = [m["file"] for m in merged]
            # Built-in en-fa stays once at the top; remote ar & tr-az appended.
            self.assertEqual(files.count("en-fa.tzf"), 1)
            self.assertIn("tr-az.tzf", files)
            self.assertIn("ar.tzf", files)


class TestUpdater(unittest.TestCase):
    def test_is_newer_version(self) -> None:
        self.assertTrue(is_newer_version("1.1.0", "1.0.0"))
        self.assertTrue(is_newer_version("v1.0.1", "1.0.0"))
        self.assertFalse(is_newer_version("1.0.0", "1.0.0"))
        self.assertFalse(is_newer_version("v0.9.9", "1.0.0"))

    def test_find_setup_asset_and_sha256(self) -> None:
        import hashlib
        import tempfile
        from pathlib import Path

        assets = [
            {
                "name": "SpeakDrop-Setup-1.1.0.exe",
                "size": 50_000_000,
                "digest": "sha256:" + "a" * 64,
                "browser_download_url": "https://example.com/SpeakDrop-Setup-1.1.0.exe",
            },
            {"name": "notes.txt", "size": 100},
        ]
        setup = find_setup_asset(assets)
        self.assertIsNotNone(setup)
        self.assertEqual(setup["name"], "SpeakDrop-Setup-1.1.0.exe")
        self.assertEqual(extract_sha256_digest(setup), "a" * 64)
        self.assertIsNone(find_setup_asset([assets[1]]))

        with tempfile.NamedTemporaryFile(delete=False) as tf:
            p = Path(tf.name)
            tf.write(b"speakdrop-test")
        try:
            real_hex = hashlib.sha256(b"speakdrop-test").hexdigest()
            self.assertTrue(verify_sha256(p, real_hex))
            self.assertFalse(verify_sha256(p, "0" * 64))
        finally:
            p.unlink(missing_ok=True)


class TestWavFallback(unittest.TestCase):
    def test_decode_stereo_44100_wav_to_mono_16k(self) -> None:
        import tempfile
        import wave
        from pathlib import Path
        import numpy as np

        sr = 44100
        n = sr // 10  # 100 ms
        stereo = np.zeros((n, 2), dtype="<i2")
        stereo[:, 0] = 16384
        stereo[:, 1] = 16384
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(stereo.tobytes())
            pcm = decode_wav_to_pcm16k(wav_path)
            self.assertEqual(pcm.dtype, np.float32)
            self.assertAlmostEqual(pcm.size, 1600, delta=2)
            self.assertAlmostEqual(float(pcm.mean()), 0.5, delta=0.01)
        finally:
            wav_path.unlink(missing_ok=True)


class TestServerBridgeAndDownloader(unittest.TestCase):
    def test_is_safe_model_name(self) -> None:
        self.assertTrue(is_safe_model_name("en-fa.tzf"))
        self.assertTrue(is_safe_model_name("silero_vad.onnx.gz"))
        self.assertFalse(is_safe_model_name("../evil.tzf"))
        self.assertFalse(is_safe_model_name("a/b.tzf"))
        self.assertFalse(is_safe_model_name(""))

    def test_http_post_dispatch_and_sse_publish(self) -> None:
        import json
        import tempfile
        import urllib.request
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            srv = LocalAssetServer(Path(td), models_dir=Path(td))
            received: list[tuple[str, dict]] = []
            srv.set_handler("engine", lambda action, payload: received.append((action, payload)))
            srv.start()
            try:
                q = srv.subscribe("dashboard")
                srv.publish("dashboard", {"cmd": "ping"})
                self.assertEqual(json.loads(q.get(timeout=1))["cmd"], "ping")
                srv.unsubscribe("dashboard", q)

                # Unauthenticated API call must be rejected (403)
                bad_req = urllib.request.Request(
                    f"{srv.base_url}/api/engine/event",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                req = urllib.request.Request(
                    f"{srv.base_url}/api/engine/event?t={srv.token}",
                    data=json.dumps({"type": "ready", "threads": 4}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                self.assertEqual(received, [("event", {"type": "ready", "threads": 4})])
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
