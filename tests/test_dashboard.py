import importlib.util
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from yt_sub_playlist.core.youtube_client import YouTubeClient


@unittest.skipUnless(importlib.util.find_spec("flask_cors"), "requires dashboard extra")
class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        backend = Path(__file__).resolve().parents[1] / "dashboard" / "backend"
        self.enterContext(patch.object(sys, "path", [str(backend), *sys.path]))
        import config_manager
        self.enterContext(patch.object(config_manager, "CONFIG_FILE", self.path / "config.json"))
        import app
        import config_api
        self.enterContext(patch.object(config_api, "config_manager", config_manager.ConfigManager()))
        self.api = app.api
        self.client = app.app.test_client()
        self.origin = {"Origin": "http://localhost:5001"}

    def test_refresh_requires_local_origin_and_explicit_boolean(self):
        with patch.object(self.api, "refresh_playlist", return_value={"success": True}) as run:
            for origin in ("https://other.example", "null", None):
                headers = {"Origin": origin} if origin else {}
                self.assertEqual(self.client.post(
                    "/api/refresh", headers=headers, json={"dry_run": False}
                ).status_code, 403)
            for body in ({}, {"dry_run": 0}, {"dry_run": "false"}, [], None):
                self.assertEqual(self.client.post(
                    "/api/refresh", headers=self.origin, json=body
                ).status_code, 400)
            run.assert_not_called()
            for dry_run in (True, False):
                self.assertEqual(self.client.post(
                    "/api/refresh", headers=self.origin, json={"dry_run": dry_run}
                ).status_code, 200)
                run.assert_called_with(dry_run=dry_run)

    def test_local_origin_check_applies_to_other_writes(self):
        blocked = self.client.post("/api/config/reset", headers={"Origin": "https://other.example"})
        self.assertEqual(blocked.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", blocked.headers)
        allowed = self.client.put("/api/config", headers={"Origin": "http://127.0.0.1:5001"},
                                  json={"max_duration_seconds": 120})
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["Access-Control-Allow-Origin"], "http://127.0.0.1:5001")

    def test_channels_and_search_normalize_subscription_snippets(self):
        with patch("yt_sub_playlist.core.youtube_client.get_authenticated_service") as service:
            client = YouTubeClient(self.path)
            first = {"items": [], "nextPageToken": "page-two"}
            second = {"items": [{"snippet": {
                "title": "Piano", "description": "sonatas", "resourceId": {"channelId": "UC1"}
            }}]}
            service.return_value.subscriptions.return_value.list.return_value.execute.side_effect = [
                first, second, first, second,
            ]
            with patch("channels_api.get_youtube_client", return_value=client):
                for suffix in ("", "/search?q=sonata"):
                    result = self.client.get("/api/channels" + suffix)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.json["channels"][0]["channel_id"], "UC1")
                    self.assertEqual(result.json["channels"][0]["channel_title"], "Piano")
