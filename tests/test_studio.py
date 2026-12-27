"""Offline regression tests for the Grok studio. All storage and image requests are isolated."""
import base64
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

import app
import auth
import imagine
from prompt_engine import SCENES, Styling, compose


class StudioTests(unittest.TestCase):
    def setUp(self):
        data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(app, "DATA", data))
        self.enterContext(patch.object(app, "auth_status", return_value={"ok": True, "email": "private"}))
        self.session = self.enterContext(patch.object(imagine, "get_session", return_value=SimpleNamespace(access_token="test")))
        self.network = self.enterContext(patch("imagine.urllib.request.urlopen"))
        self.client = self.enterContext(TestClient(app.app, base_url=f"http://127.0.0.1:{app.PORT}",
                                                   headers={"X-Velvet": "1"}))
        self.body = {"id": str(uuid4()), "adult": True, "settings": {"intensity": 10, "exposure": 10}}
        buffer = BytesIO()
        Image.new("RGB", (6, 8), color="#ea785d").save(buffer, "JPEG")
        self.jpeg = buffer.getvalue()
        self.encoded = base64.b64encode(self.jpeg).decode("ascii")
        self.response({"data": [{"b64_json": self.encoded, "respect_moderation": True}]})

    def response(self, data):
        self.network.return_value.__enter__.return_value.read.return_value = json.dumps(data).encode()

    def request_shot(self, **extras):
        result = self.client.post("/api/shots", json={**self.body, **extras})
        self.assertEqual(result.status_code, 200, result.text)
        return self.client.get("/api/shots/" + result.json()["id"]).json()

    def test_catalogue_and_preview(self):
        config = self.client.get("/api/studio").json()
        self.assertEqual(len(config["scenes"]), 8)
        self.assertTrue(config["connected"])
        self.assertNotIn("private", str(config))
        for key in ("intensity", "exposure"):
            self.assertEqual(config["defaults"][key], 10)
        for scene in SCENES:
            prompts = {compose(Styling(scene=scene, intensity=i, exposure=j))
                       for i in range(1, 11) for j in range(1, 11)}
            self.assertEqual(len(prompts), 100)
            self.assertTrue(all("fictional adult" in p and "opaque" in p for p in prompts))
        self.client.post("/api/preview", json={}).raise_for_status()
        self.network.assert_not_called()

    def test_save_and_reuse(self):
        settings = {"exposure": 10, "intensity": 10, "resolution": "2k", "ratio": "9:16"}
        expected = self.client.post("/api/preview", json=settings).json()["prompt"]
        shot = self.request_shot(settings=settings)
        self.assertEqual(shot["state"], "done")
        request = self.network.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.x.ai/v1/images/generations")
        self.assertEqual(json.loads(request.data), {
            "prompt": expected, "model": "grok-imagine-image-2.0", "resolution": "2k", "n": 1,
            "response_format": "b64_json", "aspect_ratio": "9:16",
        })
        self.request_shot(settings=settings)
        self.network.assert_called_once()
        self.assertEqual(self.client.post("/api/shots", json=self.body).status_code, 409)
        path = "/api/shots/" + shot["id"]
        self.assertEqual(self.client.get(path+"/photo?download=true").content, self.jpeg)
        self.assertEqual(self.client.get(path+"/photo?thumb=true").headers["content-type"], "image/webp")
        self.client.patch(path, json={"liked": True}).raise_for_status()
        self.assertTrue(self.client.get("/api/shots").json()[0]["liked"])
        edited = self.request_shot(id=str(uuid4()), settings={"reference": shot["id"]})
        self.assertEqual(edited["state"], "done")
        request = self.network.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.x.ai/v1/images/edits")
        payload = json.loads(request.data)
        self.assertEqual(payload["image"]["url"], "data:image/jpeg;base64," + self.encoded)
        self.assertNotIn("28-year-old", payload["prompt"])

    def test_moderation_no_retry_no_photo(self):
        blocked = {"code": "imagine:content-moderated", "error": "Generated image rejected by content moderation.",
                   "usage": {"cost_in_usd_ticks": 400000000}}
        self.network.side_effect = HTTPError("https://api.x.ai", 400, "blocked", {}, BytesIO(json.dumps(blocked).encode()))
        self.assertEqual(self.request_shot()["state"], "moderated")
        self.assertEqual(self.request_shot()["state"], "moderated")
        self.network.assert_called_once()
        self.network.side_effect = None
        self.response({"data": [{"respect_moderation": False, "b64_json": self.encoded}]})
        second = self.request_shot(id=str(uuid4()))
        self.assertEqual(second["state"], "moderated")
        self.assertEqual(self.network.call_count, 2)
        self.assertEqual(self.client.get("/api/shots").json(), [])
        self.assertEqual(self.client.get("/api/shots/" + second["id"] + "/photo").status_code, 404)

    def test_malformed_and_rate_limited_responses(self):
        self.response({"data": [{"b64_json": "invalid"}]})
        self.assertEqual(self.request_shot()["state"], "failed")
        self.network.side_effect = HTTPError("https://api.x.ai", 429, "busy", {}, BytesIO(b"{}"))
        self.assertIn("한도", self.request_shot(id=str(uuid4()))["message"])
        self.assertEqual(self.network.call_count, 2)
        self.assertEqual(self.client.get("/api/shots").json(), [])

    def test_private_requests_and_input_checks(self):
        for changes in ({"adult": False}, {"settings": {"scene": "unknown"}}, {"settings": {"intensity": 11}},
                        {"settings": {"exposure": 0}}, {"settings": {"ratio": "3:1"}},
                        {"settings": {"prompt": "user text"}}, {"settings": {"model": "another-provider"}}):
            self.assertEqual(self.client.post("/api/shots", json={**self.body, **changes}).status_code, 422)
        ref = {"reference": str(uuid4())}
        self.assertEqual(self.client.post("/api/shots", json={**self.body, "settings": ref}).status_code, 404)
        for headers in ({"origin": "https://example.org"}, {"x-velvet": ""}, {"Host": "example.org"}):
            self.assertEqual(self.client.post("/api/shots", json=self.body, headers=headers).status_code, 403)
        self.assertEqual(self.client.get("/looks/unknown.jpg").status_code, 404)
        self.network.assert_not_called()

    def test_single_flight(self):
        with patch.object(app, "shoot") as shoot:
            first = self.request_shot()
            self.assertEqual(self.client.get("/api/studio").json()["active"], first["id"])
            conflict = self.client.post("/api/shots", json={**self.body, "id": str(uuid4())})
            self.assertEqual(conflict.status_code, 409)
            shoot.assert_called_once()
        self.network.assert_not_called()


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
