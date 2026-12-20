import unittest
from unittest.mock import patch
from astra_plugin_sdk import (
    MusicControlRequest,
    MusicPlayRequest,
    MusicQueueRequest,
    MusicSearchRequest,
    MusicRefusal,
)

from src.plugin import YouTubeMusicDesktop, _queue_item, _track_state
from src.ytmd import YTMDClient, artwork_url, duration_seconds


class HelpersTest(unittest.TestCase):
    def test_track_state_mapping(self):
        self.assertEqual(_track_state(0), "paused")
        self.assertEqual(_track_state(1), "playing")
        self.assertEqual(_track_state(2), "buffering")
        self.assertEqual(_track_state(-1), "stopped")

    def test_artwork_chooses_largest_secure_thumbnail(self):
        self.assertEqual(artwork_url([
            {"url": "https://example/small", "width": 10, "height": 10},
            {"url": "http://insecure", "width": 1000, "height": 1000},
            {"url": "https://example/large", "width": 100, "height": 100},
        ]), "https://example/large")
        self.assertEqual(artwork_url([{"url": "https://example/no-size", "width": "bad"}]), "https://example/no-size")
        self.assertEqual(artwork_url([{"url": None}]), "")

    def test_duration_parsing(self):
        self.assertEqual(duration_seconds("3:12"), 192.0)
        self.assertEqual(duration_seconds("1:02:03"), 3723.0)
        self.assertEqual(duration_seconds(None), 0.0)

    def test_queue_item_conversion(self):
        item = _queue_item({"videoId": "abc", "title": "Song", "author": "Artist", "duration": "2:00"})
        self.assertEqual(item.item_ref, "abc")
        self.assertEqual(item.title, "Song")
        self.assertEqual(item.duration_seconds, 120.0)

    def test_client_refreshes_missing_token(self):
        client = YTMDClient(token=None)
        client.token = None
        with patch("src.ytmd.get_saved_token", return_value="saved-token"):
            self.assertEqual(client.refresh_token(), "saved-token")


class PluginHookTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.plugin = YouTubeMusicDesktop()
        self.plugin.client.token = "test-token"

    async def test_search_maps_track_items(self):
        self.plugin.catalogue.search = lambda *args, **kwargs: [{
            "videoId": "vid1", "title": "Track", "artists": [{"name": "Artist"}],
            "album": {"name": "Record"}, "duration": "3:00", "thumbnails": [],
        }]
        result = await self.plugin.music_search(MusicSearchRequest(query="track", limit=4))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].item_ref, "vid1")
        self.assertEqual(result[0].subtitle, "Artist")
        self.assertEqual(result[0].album, "Record")
        self.assertEqual(result[0].duration_seconds, 180.0)

    async def test_play_now_sends_video_id(self):
        self.plugin.client.command = lambda *args: calls.append(args)
        calls = []
        result = await self.plugin.music_play(MusicPlayRequest(item_ref="vid1", mode="now"))
        self.assertEqual(calls, [("changeVideo", {"videoId": "vid1"})])
        self.assertEqual(result.session_key, "ytmd-main")

    async def test_control_seek_maps_to_companion_command(self):
        calls = []
        self.plugin.client.command = lambda *args: calls.append(args)
        await self.plugin.music_control(MusicControlRequest(session_key="ytmd-main", action="seek", value="42"))
        self.assertEqual(calls, [("seekTo", 42.0)])

    async def test_search_ignores_other_services_and_rejects_other_kinds(self):
        result = await self.plugin.music_search(MusicSearchRequest(query="track", service_id="other"))
        self.assertEqual(result, [])
        with self.assertRaises(MusicRefusal):
            await self.plugin.music_search(MusicSearchRequest(query="artist", kind="artist"))

    async def test_play_rejects_unknown_target_session(self):
        with self.assertRaises(MusicRefusal):
            await self.plugin.music_play(
                MusicPlayRequest(item_ref="vid1", session_key="unrelated-session")
            )

    async def test_shuffle_requires_explicit_valid_state(self):
        with self.assertRaises(MusicRefusal):
            await self.plugin.music_control(
                MusicControlRequest(session_key="ytmd-main", action="shuffle", value="toggle")
            )

    async def test_queue_keeps_current_index_when_truncated(self):
        self.plugin.last_state = {
            "player": {
                "queue": {
                    "items": [{"videoId": str(i), "title": str(i)} for i in range(10)],
                    "selectedItemIndex": 7,
                }
            }
        }
        queue = await self.plugin.music_get_queue(MusicQueueRequest(session_key="ytmd-main", limit=4))
        self.assertEqual(len(queue.items), 4)
        self.assertEqual(queue.items[queue.current_index].item_ref, "7")

    async def test_control_rejects_unknown_session(self):
        with self.assertRaises(MusicRefusal):
            await self.plugin.music_control(
                MusicControlRequest(session_key="some-other-session", action="pause")
            )


if __name__ == "__main__":
    unittest.main()
