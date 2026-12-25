import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import crosspost as bot


REQUIRED = [
    "YT_CHANNEL_ID", "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN",
    "IG_ACCESS_TOKEN", "IG_USER_ID",
]
ENV = {key: "test-value" for key in REQUIRED}
VIDEO = {"id": "yt-test", "title": "Test video"}
REEL = {"id": "ig-test", "media_type": "VIDEO", "media_product_type": "REELS"}


class SafetyTests(unittest.TestCase):
    def test_missing_credentials_cli(self):
        env = dict(os.environ)
        for key in REQUIRED:
            env.pop(key, None)
        env.update({key: "test-value" for key in REQUIRED if not key.startswith("IG_")})
        env.pop("DRY_RUN", None)
        completed = subprocess.run(
            [sys.executable, "-B", str(Path(bot.__file__))],
            env=env, capture_output=True, text=True,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("BLOCKED", completed.stderr)
        self.assertIn("IG_ACCESS_TOKEN, IG_USER_ID", completed.stderr)
        self.assertNotIn("test-value", completed.stderr)

    def test_default_and_invalid_modes_fail_closed(self):
        for value in (None, "", "false", "1", "typo", "0"):
            with patch.dict(os.environ, clear=True):
                if value is not None:
                    os.environ["DRY_RUN"] = value
                importlib.reload(bot)
                self.assertEqual(bot.DRY_RUN, value != "0")
        importlib.reload(bot)

    def test_dry_run_preserves_initialized_and_uninitialized_state(self):
        for initialized in (False, True):
            with self.subTest(initialized=initialized), tempfile.TemporaryDirectory() as d:
                state_file = Path(d) / "state.json"
                original = json.dumps({"initialized": initialized, "yt_seen": [], "ig_seen": []})
                state_file.write_text(original)
                oauth = Mock(ok=True)
                oauth.json.return_value = {"access_token": "mock-token"}
                with (
                    patch.dict(os.environ, ENV, clear=True),
                    patch.object(bot, "STATE_FILE", state_file),
                    patch.object(bot, "DRY_RUN", True),
                    patch.object(bot.requests, "post", return_value=oauth) as refresh,
                    patch.object(bot, "yt_latest_videos", return_value=[VIDEO]),
                    patch.object(bot, "ig_recent_media", return_value=[REEL]),
                    patch.object(bot, "ig_publish_video") as ig_publish,
                    patch.object(bot, "yt_upload_short") as yt_publish,
                    patch.object(bot, "yt_download") as download,
                ):
                    bot.main()
                    self.assertEqual(state_file.read_text(), original)
                    ig_publish.assert_not_called()
                    yt_publish.assert_not_called()
                    download.assert_not_called()
                    refresh.assert_called_once()
                    self.assertEqual(refresh.call_args.args[0], "https://oauth2.googleapis.com/token")

    def test_rejected_refresh_blocks_without_feed_reads(self):
        oauth = Mock(ok=False)
        with (
            patch.dict(os.environ, ENV, clear=True),
            patch.object(bot, "DRY_RUN", True),
            patch.object(bot.requests, "post", return_value=oauth),
            patch.object(bot, "yt_latest_videos") as yt,
            patch.object(bot, "ig_recent_media") as ig,
        ):
            with self.assertRaisesRegex(SystemExit, "OAuth refresh rejected"):
                bot.main()
            yt.assert_not_called()
            ig.assert_not_called()

    def test_upload_functions_independently_blocked(self):
        with patch.object(bot, "DRY_RUN", True), patch.object(bot.requests, "post") as post:
            with self.assertRaisesRegex(RuntimeError, "Publishing forbidden"):
                bot.ig_publish_video("not-a-file", "REELS")
            with self.assertRaisesRegex(RuntimeError, "Publishing forbidden"):
                bot.yt_upload_short("not-a-file", "test")
            post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
