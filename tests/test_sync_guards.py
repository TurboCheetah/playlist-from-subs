import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from googleapiclient.errors import HttpError
from httplib2 import Response

from scripts.csv_to_json import csv_to_playlist_json
from yt_sub_playlist import __main__ as cli
from yt_sub_playlist.config import env_loader
from yt_sub_playlist.core.playlist_manager import PlaylistManager
from yt_sub_playlist.core.youtube_client import YouTubeClient


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.config_path = self.path / "config.json"
        self.enterContext(patch.object(env_loader, "CONFIG_JSON_PATH", self.config_path))
        self.enterContext(patch.object(env_loader, "load_dotenv"))
        self.enterContext(patch.dict(os.environ, {
            "PLAYLIST_ID": "PLtest", "YT_SUB_PLAYLIST_DATA_DIR": str(self.path)
        }, clear=True))
        self.service = self.enterContext(patch(
            "yt_sub_playlist.core.youtube_client.get_authenticated_service"
        )).return_value
        self.subscriptions = self.service.subscriptions.return_value.list.return_value.execute
        self.items = self.service.playlistItems.return_value.list.return_value.execute
        self.insert = self.service.playlistItems.return_value.insert

    def test_unreadable_or_invalid_config_aborts_before_auth(self):
        self.assertEqual(env_loader.load_config()["max_videos"], 50)
        for bad in [
            "{", "[]", '{"date_filter_mode":"days"}', '{"max_videos":1.5}',
            '{"channel_filter_mode":"blocklist","channel_blocklist":"bad"}',
            '{"keyword_filter_mode":"include","keyword_include":[]}',
            '{"skip_live_content":"yes"}',
        ]:
            with self.subTest(bad=bad):
                self.config_path.write_text(bad)
                with self.assertRaises(ValueError):
                    env_loader.load_config()
        self.config_path.unlink()
        self.config_path.mkdir()
        with self.assertRaises(OSError):
            env_loader.load_config()

    def test_days_cutoff_and_limit_precedence(self):
        self.config_path.write_text(json.dumps({
            "date_filter_mode": "days", "date_filter_days": 7, "max_videos": 3
        }))
        os.environ["MAX_VIDEOS_TO_FETCH"] = "2"
        self.assertEqual(env_loader.load_config()["max_videos"], 2)
        with patch.object(sys, "argv", ["sync", "--limit", "1"]), \
                patch.object(PlaylistManager, "get_or_create_playlist", return_value="PLtest"), \
                patch.object(PlaylistManager, "sync_subscription_videos_to_playlist",
                             autospec=True, return_value=[]) as sync:
            cli.main()
        self.assertEqual(sync.call_args.args[0].config["max_videos"], 1)
        expected = datetime.now(timezone.utc).date() - timedelta(days=7)
        self.assertEqual(sync.call_args.kwargs["published_after"], f"{expected}T00:00:00Z")

    def test_limit_rejected_before_playlist_creation(self):
        for limit in ("0", "-2", "201"):
            with self.subTest(limit=limit), patch.object(sys, "argv", ["sync", "--limit", limit]), \
                    patch.object(cli, "PlaylistManager") as manager:
                with self.assertRaises(SystemExit) as exit:
                    cli.main()
                self.assertNotEqual(exit.exception.code, 0)
                manager.assert_not_called()

    def test_failed_subscription_listing_fails_run(self):
        self.subscriptions.side_effect = HttpError(Response({"status": 503}), b"unavailable")
        with patch.object(sys, "argv", ["sync"]), \
                patch.object(PlaylistManager, "get_or_create_playlist", return_value="PLtest"):
            with self.assertRaises(SystemExit) as exit:
                cli.main()
        self.assertEqual(exit.exception.code, 1)
        self.insert.assert_not_called()

    def test_empty_subscription_listing_succeeds(self):
        self.subscriptions.return_value = {"items": []}
        self.assertEqual(YouTubeClient(self.path).get_recent_uploads_from_subscriptions(
            "2026-01-01T00:00:00Z"
        ), [])

    def test_membership_failure_on_second_page_prevents_all_writes(self):
        self.items.side_effect = [
            {"items": [], "nextPageToken": "2"},
            HttpError(Response({"status": 503}), b"unavailable")
        ]
        with self.assertRaises(HttpError):
            YouTubeClient(self.path).add_videos_to_playlist("PLtest", ["existing"])
        self.insert.assert_not_called()

    def test_malformed_membership_cache_requires_a_fresh_read(self):
        client = YouTubeClient(self.path)
        cache = self.path / "playlist_cache" / "existing_playlist_items_PLtest.json"
        cache.write_text('{"playlist_id":"PLtest","video_ids":"broken"}')
        self.items.return_value = {"items": [{"contentDetails": {"videoId": "existing"}}]}
        self.assertEqual(client.add_videos_to_playlist("PLtest", ["existing"]), {"existing": True})
        self.items.assert_called_once()
        self.insert.assert_not_called()

    def test_empty_allowlist_fails_closed_and_legacy_whitelist_still_works(self):
        video = dict(video_id="A", title="test", channel_id="UC1",
                     channel_title="Channel", duration_seconds=70)
        for config, expected in [
            ({"channel_filter_mode": "allowlist", "channel_allowlist": None}, []),
            ({"channel_filter_mode": "allowlist", "channel_allowlist": []}, []),
            ({"channel_whitelist": ["UC1"]}, [video]),
            ({}, [video]),
        ]:
            with self.subTest(config=config):
                self.config_path.write_text(json.dumps(config))
                manager = PlaylistManager(env_loader.load_config())
                self.assertEqual(manager.filter.filter_videos([video]), expected)

    def test_dashboard_filters_and_global_limit_apply_to_paged_uploads(self):
        self.config_path.write_text(json.dumps(dict(
            max_duration_seconds=120, date_filter_mode="date_range",
            date_filter_start="2024-04-10", date_filter_end="2024-04-10",
            keyword_filter_mode="include", keyword_include=["cat"],
            keyword_search_description=True, min_duration_seconds=110, max_videos=10,
        )))
        os.environ["VIDEO_MIN_DURATION_SECONDS"] = "60"
        self.subscriptions.return_value = {"items": [
            {"snippet": {"title": "A", "resourceId": {"channelId": "UC1"}}},
            {"snippet": {"title": "B", "resourceId": {"channelId": "UC2"}}},
        ]}
        self.service.channels.return_value.list.return_value.execute.return_value = {
            "items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]
        }

        def item(vid, when="2024-04-10T00:00:00Z", desc="CAT"):
            return {"contentDetails": {"videoId": vid}, "snippet": {
                "publishedAt": when, "title": vid, "channelId": "UC1", "description": desc
            }}

        self.items.side_effect = [
            {"items": [item(str(i), "2024-04-11T00:00:00Z") for i in range(6)],
             "nextPageToken": "older"},
            {"items": [item("long"), item("mismatch", desc="other"), item("first")]},
            {"items": [item("second")]},
        ]
        self.service.videos.return_value.list.return_value.execute.return_value = {
            "items": [{"id": vid, "snippet": {}, "contentDetails": {
                "duration": "PT5M" if vid == "long" else "PT90S"
            }} for vid in ("long", "mismatch", "first", "second")]
        }
        with patch.object(sys, "argv", ["sync", "--limit", "1"]), \
                patch.object(PlaylistManager, "get_or_create_playlist", return_value="PLtest"), \
                patch.object(YouTubeClient, "add_videos_to_playlist", return_value={"first": True}) as add:
            cli.main()
        add.assert_called_once_with("PLtest", ["first"])

    def test_csv_input_preserved_for_unusual_filenames_and_aliases(self):
        for name in ("report.CSV", "report"):
            source = self.path / name
            data = "title,video_id\nexample,123\n"
            source.write_text(data)
            result = csv_to_playlist_json(str(source))
            self.assertEqual(source.read_text(), data)
            self.assertEqual(json.loads(Path(result).read_text())[0]["title"], "example")
            alias = self.path / (name + ".alias")
            alias.hardlink_to(source)
            self.assertIsNone(csv_to_playlist_json(str(source), str(alias)))
            self.assertEqual(source.read_text(), data)
