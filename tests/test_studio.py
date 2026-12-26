"""Offline checks. No real account, image request, gallery write or consent change."""

import json
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi import HTTPException

import app
import auth
import imagine
import prompt_engine as engine


class StyleTests(unittest.TestCase):
    def test_all_combinations(self):
        cfg = engine.load_principles()
        with patch.object(engine, "load_principles", return_value=cfg):
            directions = {i: engine.intensity_meta(i)["boost"] for i in range(1, 11)}
            cuts = {i: engine.exposure_meta(i)["boost"] for i in range(1, 11)}
            for meta in (engine.intensity_meta(), engine.exposure_meta()):
                self.assertEqual(len(set(meta["descriptions"].values())), 10)
                self.assertEqual(len(set(meta["labels"].values())), 10)
            self.assertEqual(len(set(directions.values())), 10)
            self.assertEqual(len(set(cuts.values())), 10)
            guard = cfg["tone_guard"]["append_if_missing"]
            self.assertIn("Fictional adults", guard)
            self.assertIn("Opaque", guard)
            for preset in engine.load_presets():
                self.assertIn("Fabric and design:", preset["prompt"])
                self.assertNotRegex(preset["prompt"], r"(Swimwear|Wardrobe|Outfit):")
                seen = set()
                for i, direction in directions.items():
                    for e, cut in cuts.items():
                        prompt, mood, outfit = engine.prepare_preset_prompt(preset, intensity=i, exposure=e)
                        self.assertEqual((mood["level"], outfit["level"]), (i, e))
                        self.assertEqual(prompt.count(guard), 1)
                        self.assertEqual(prompt, f"{preset['prompt']} Direction: {direction} Wardrobe cut: {cut} {guard}")
                        self.assertNotIn("OVERRIDE", prompt)
                        seen.add(prompt)
                self.assertEqual(len(seen), 100)

    def test_custom_uses_design_and_keeps_extra_and_identity(self):
        for wardrobe in engine.list_builder_options()["wardrobes"]:
            result = engine.build_custom_prompt(
                wardrobe_id=wardrobe["id"], intensity=10, exposure=1,
                identity_mode=True, character_name="Private name", extra="Keep the blue scarf.",
            )
            prompt = result["prompt"]
            self.assertTrue(prompt.startswith("CRITICAL IDENTITY LOCK"))
            self.assertNotIn("Private name", prompt)
            self.assertIn("Keep the blue scarf.", prompt)
            self.assertIn(wardrobe["en"], prompt)
            self.assertIn("High neck", prompt)
            self.assertNotIn("bikini", prompt.lower())

    def test_random_and_raw(self):
        built = engine.build_random_prompt(intensity=1, exposure=10)
        self.assertIn(engine.intensity_meta(1)["boost"], built["prompt"])
        self.assertIn(engine.exposure_meta(10)["boost"], built["prompt"])
        raw = "Fictional adult model. Keep the linen opaque. No nudity."
        prompt, _, _ = engine.apply_style_controls(raw, intensity=10, exposure=10)
        self.assertTrue(prompt.startswith(raw))
        self.assertEqual(engine.apply_tone_guard(prompt), prompt)

    def test_defaults_and_limits(self):
        self.assertEqual((engine.clamp_intensity(None), engine.clamp_exposure(None)), (7, 3))
        self.assertEqual((engine.clamp_intensity(11), engine.clamp_exposure(-3)), (10, 1))

    @patch.object(app, "get_active_default", return_value=None)
    @patch.object(app, "generate_or_edit", return_value=[])
    @patch.object(app, "adult_consent_ok", return_value=True)
    def test_preview_is_local_and_matches_generation(self, consent, generate, active):
        for handler, model, params in [
            (app.api_generate_preset, app.GeneratePresetBody, {"preset_id": 1}),
            (app.api_generate_custom, app.GenerateCustomBody, {"wardrobe_id": "denim_set"}),
        ]:
            generate.reset_mock()
            preview = handler(model(**params, intensity=10, exposure=10, preview_only=True, async_job=True))
            generate.assert_not_called()
            self.assertEqual(preview["images"], [])
            handler(model(**params, intensity=10, exposure=10))
            generate.assert_called_once()
            self.assertEqual(preview["prompt"], generate.call_args.kwargs["prompt"])
            self.assertEqual(imagine.DEFAULT_MODEL, generate.call_args.kwargs["model"])

    def test_guards_still_apply(self):
        with patch.object(app, "adult_consent_ok", return_value=False):
            with self.assertRaises(HTTPException) as error:
                app.api_generate_preset(app.GeneratePresetBody(preset_id=1, intensity=10, exposure=10))
            self.assertEqual(error.exception.status_code, 403)
        with patch.object(app, "get_character", return_value={"source": "upload"}):
            with self.assertRaises(HTTPException) as error:
                app._resolve_character("upload")
            self.assertEqual(error.exception.status_code, 403)


def api_error(code, detail):
    return HTTPError("https://api.x.ai", code, "Error", {}, BytesIO(json.dumps(detail).encode()))


class ResponseTests(unittest.TestCase):
    def setUp(self):
        session = patch.object(imagine, "get_session", return_value=SimpleNamespace(access_token="fixture"))
        self.session = session.start()
        self.addCleanup(session.stop)
        network = patch("imagine.urllib.request.urlopen")
        self.request = network.start()
        self.addCleanup(network.stop)

    def test_policy_http_errors_never_retry(self):
        for code in (400, 403, 422):
            for ref in (None, Path(__file__)):
                self.request.reset_mock()
                self.session.reset_mock()
                self.request.side_effect = api_error(code, {"error": {"message": "Rejected by content moderation"}})
                with self.assertRaises(imagine.ModerationError):
                    imagine.generate_or_edit(prompt="test", reference_path=ref)
                self.request.assert_called_once()
                self.session.assert_called_once_with()

    def test_grok_content_moderated_stops_the_studio_request(self):
        self.request.side_effect = api_error(400, {
            "code": "imagine:content-moderated",
            "error": "Generated image rejected by content moderation.",
            "usage": {"cost_in_usd_ticks": 400000000},
        })
        with (
            patch.object(app, "adult_consent_ok", return_value=True),
            patch.object(app, "get_active_default", return_value=None),
            patch.object(imagine, "_persist_response_images") as save,
        ):
            with self.assertRaises(HTTPException) as error:
                app.api_generate_preset(app.GeneratePresetBody(preset_id=23, intensity=10, exposure=10))
            self.assertEqual(error.exception.status_code, 422)
            self.assertEqual(error.exception.detail["code"], "moderated")
            self.request.assert_called_once()
            request = self.request.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.x.ai/v1/images/generations")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], imagine.DEFAULT_MODEL)
            self.assertIn(engine.intensity_meta(10)["boost"], payload["prompt"])
            self.assertIn(engine.exposure_meta(10)["boost"], payload["prompt"])
            save.assert_not_called()

    def test_moderated_image_is_not_saved_or_downloaded(self):
        for payload in [
            {"data": [{"respect_moderation": False, "url": "https://example.invalid"}]},
            {"data": [], "error": {"code": "content_policy_violation"}},
            {"data": [{"finish_reason": "content_filter"}]},
        ]:
            self.request.reset_mock()
            self.request.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            with patch.object(imagine, "_persist_response_images") as save:
                with self.assertRaises(imagine.ModerationError):
                    imagine.generate_image(prompt="test")
                save.assert_not_called()
            self.request.assert_called_once()

    def test_partial_batch_retains_allowed_items(self):
        good = {"respect_moderation": True, "url": "https://example.invalid/allowed"}
        response = {"data": [{"moderated": True}, good]}
        with patch.object(imagine, "_api_request", return_value=response):
            self.assertEqual(imagine._request_images("/images/generations", {}), [good])

    def test_other_api_errors_are_not_moderation(self):
        for code in (400, 401, 403, 429):
            self.request.reset_mock()
            self.request.side_effect = api_error(code, {"message": "not available"})
            with self.assertRaises(imagine.ImagineError) as error:
                imagine.generate_image(prompt="test")
            self.assertEqual(error.exception.status, code)
            self.request.assert_called_once()

    def test_format_fallback_keeps_prompt_and_model(self):
        payload = {"prompt": "test", "model": imagine.DEFAULT_MODEL, "response_format": "b64_json"}
        with patch.object(imagine, "_api_request", side_effect=[
            imagine.ImagineError("bad field", 400, {"message": "unsupported response_format"}),
            {"data": [{"url": "ok"}]},
        ]) as api:
            self.assertEqual(imagine._request_images("/images/generations", payload), [{"url": "ok"}])
            self.assertEqual(api.call_args.args[2], {"prompt": "test", "model": imagine.DEFAULT_MODEL})


class AuthTests(unittest.TestCase):
    @patch.object(auth.subprocess, "run")
    def test_expired_session_and_cli_renewal(self, run):
        expired = {"local": {"key": "old", "expires_at": "2000-01-01T00:00:00Z"}}
        fresh = {"local": {"key": "new", "expires_at": "2099-01-01T00:00:00Z"}}
        with patch.object(auth, "_load_raw", return_value=expired):
            self.assertFalse(auth.auth_status()["ok"])
        with patch.object(auth, "_load_raw", side_effect=[expired, expired, fresh]):
            self.assertEqual(auth.get_session().access_token, "new")
        self.assertEqual(run.call_args.args[0], ["grok", "models"])


if __name__ == "__main__":
    unittest.main()
