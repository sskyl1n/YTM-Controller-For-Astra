"""Astra music provider for YouTube Music Desktop App."""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any

from astra_plugin_sdk import (
    MusicControlRequest,
    MusicErrorCode,
    MusicItem,
    MusicPlayed,
    MusicPlayRequest,
    MusicQueue,
    MusicQueueRequest,
    MusicRefusal,
    MusicSearchRequest,
    MusicService,
    MusicSession,
    Plugin,
)
from requests import HTTPError, RequestException
from ytmusicapi import YTMusic

from src.ytmd import YTMDClient, artwork_url, duration_seconds

log = logging.getLogger(__name__)
SERVICE_ID = "youtube-music-desktop"
SESSION_KEY = "ytmd-main"
POLL_INTERVAL = 5.5  # Companion API v1 rate-limits /state to one request per 5 seconds.


def _track_state(value: Any) -> str:
    return {0: "paused", 1: "playing", 2: "buffering"}.get(value, "stopped")


def _queue_item(raw: dict[str, Any]) -> MusicItem | None:
    if not isinstance(raw, dict):
        return None
    video_id = raw.get("videoId") or raw.get("video_id")
    if not video_id:
        return None
    return MusicItem(
        item_ref=str(video_id),
        kind="track",
        title=str(raw.get("title") or "Unknown title"),
        subtitle=str(raw.get("author") or ""),
        artwork_url=artwork_url(raw.get("thumbnails")),
        duration_seconds=duration_seconds(raw.get("duration")),
        service_id=SERVICE_ID,
    )


class YouTubeMusicDesktop(Plugin):
    def __init__(self) -> None:
        super().__init__()
        self.client = YTMDClient()
        self.catalogue = YTMusic()
        self.last_state: dict[str, Any] | None = None
        self.poll_task: asyncio.Task | None = None

    async def on_config_changed(self, config: dict) -> None:
        url = config.get("companion_url", "http://127.0.0.1:9863")
        self.client = YTMDClient(base_url=url)
        # The token remains in the OS credential store, never in Astra config.
        # Do not cache token availability here: authorization may be completed
        # after the plugin process has already started.
        log.info(
            "YTMD Companion API configured at %s; credential %s",
            self.client.base_url,
            "available" if await asyncio.to_thread(self.client.refresh_token) else "missing",
        )

    async def on_start(self) -> None:
        self.poll_task = asyncio.create_task(self._state_loop())

    async def on_shutdown(self) -> None:
        if self.poll_task:
            self.poll_task.cancel()
            try:
                await self.poll_task
            except asyncio.CancelledError:
                pass

    async def _state_loop(self) -> None:
        while True:
            try:
                await self._refresh_state()
            except Exception:
                log.exception("Unexpected error while refreshing YTMD state")
                self.last_state = None
                self.music.publish(
                    [MusicService(SERVICE_ID, "YouTube Music Desktop", status="error", status_message="Could not read YTMD state", can_search=True)],
                    [],
                )
            await asyncio.sleep(POLL_INTERVAL)

    async def _command(self, command: str, data: Any = None) -> None:
        if not await asyncio.to_thread(self.client.refresh_token):
            raise MusicRefusal(MusicErrorCode.AUTH, "Authorize this plugin with YTMD Companion API")
        try:
            await asyncio.to_thread(self.client.command, command, data)
        except HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 401:
                raise MusicRefusal(MusicErrorCode.AUTH, "YTMD Companion API authorization expired") from exc
            raise MusicRefusal(MusicErrorCode.UNAVAILABLE, "YTMD Companion API rejected the command") from exc
        except RequestException as exc:
            raise MusicRefusal(MusicErrorCode.UNAVAILABLE, "YTMD Companion API is not reachable") from exc

    async def _refresh_state(self) -> None:
        if not await asyncio.to_thread(self.client.refresh_token):
            self.last_state = None
            self.music.publish(
                [MusicService(SERVICE_ID, "YouTube Music Desktop", status="signed_out", status_message="Authorize Companion API; see plugin README", can_search=True)],
                [],
            )
            return
        try:
            state = await asyncio.to_thread(self.client.state)
        except HTTPError as exc:
            status = "signed_out" if exc.response is not None and exc.response.status_code == 401 else "error"
            self.last_state = None
            self.music.publish(
                [MusicService(SERVICE_ID, "YouTube Music Desktop", status=status, status_message="Companion API unavailable or authorization expired", can_search=True)],
                [],
            )
            log.info("Companion API state request failed: %s", exc)
            return
        except RequestException as exc:
            self.last_state = None
            self.music.publish(
                [MusicService(SERVICE_ID, "YouTube Music Desktop", status="error", status_message="Start YTMD and enable Companion Server", can_search=True)],
                [],
            )
            log.info("Companion API is not reachable: %s", exc)
            return

        self.last_state = state
        video = state.get("video") or {}
        player = state.get("player") or {}
        track_state = player.get("trackState", -1)
        details = video if video.get("id") else {}
        if not details:
            self.music.publish([MusicService(SERVICE_ID, "YouTube Music Desktop", can_search=True, can_play=True)], [])
            return
        session = MusicSession(
            session_key=SESSION_KEY,
            service_id=SERVICE_ID,
            this_device=True,
            device_name="YouTube Music Desktop",
            exclusive_app_hints=["ytmdesktop", "ytmdesktop.exe"],
            status=_track_state(track_state),
            title=str(details.get("title") or ""),
            artist=str(details.get("author") or ""),
            album=str(details.get("album") or ""),
            artwork_url=artwork_url(details.get("thumbnails")),
            position_seconds=float(player.get("videoProgress") or 0),
            duration_seconds=float(details.get("durationSeconds") or 0),
            track_ref=str(details.get("id") or ""),
            track_url=f"https://music.youtube.com/watch?v={details.get('id')}" if details.get("id") else "",
            liked=details.get("likeStatus") == 2,
            shuffle=bool((player.get("queue") or {}).get("shuffleEnabled", False)),
            repeat={0: "off", 1: "context", 2: "track"}.get((player.get("queue") or {}).get("repeatMode"), "off"),
            volume_percent=int(player.get("volume", -1)) if player.get("volume") is not None else -1,
            controls=["play", "pause", "next", "previous", "seek", "like", "unlike", "shuffle", "repeat", "volume", "queue", "play_into"],
        )
        self.music.publish([MusicService(SERVICE_ID, "YouTube Music Desktop", can_search=True, can_play=True)], [session])

    async def music_search(self, request: MusicSearchRequest) -> list[MusicItem]:
        if request.service_id and request.service_id != SERVICE_ID:
            return []
        if request.kind and request.kind != "track":
            raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "YouTube Music search currently supports tracks only")
        query = request.query.strip()
        if not query:
            return []
        try:
            rows = await asyncio.to_thread(
                self.catalogue.search,
                query,
                filter="songs",
                limit=max(1, min(request.limit, 20)),
            )
        except Exception as exc:
            log.info("YouTube Music catalogue search failed: %s", exc)
            raise MusicRefusal(MusicErrorCode.UNAVAILABLE, "YouTube Music search is temporarily unavailable") from exc
        items: list[MusicItem] = []
        for row in rows:
            video_id = row.get("videoId")
            if not video_id:
                continue
            artists = row.get("artists") or []
            artist = ", ".join(str(a.get("name", "")) for a in artists if isinstance(a, dict))
            album = row.get("album") or {}
            items.append(MusicItem(
                item_ref=str(video_id), kind="track", title=str(row.get("title") or "Unknown title"),
                subtitle=artist, album=str(album.get("name", "")) if isinstance(album, dict) else "",
                artwork_url=artwork_url(row.get("thumbnails")), duration_seconds=duration_seconds(row.get("duration_seconds") or row.get("duration")),
                service_id=SERVICE_ID,
            ))
        return items

    async def music_control(self, request: MusicControlRequest) -> None:
        if request.session_key != SESSION_KEY:
            raise MusicRefusal(MusicErrorCode.NO_ACTIVE_DEVICE, "YouTube Music Desktop session is not available")
        action = request.action
        if action in ("play", "pause", "next", "previous"):
            await self._command(action)
        elif action == "seek":
            try:
                value = float(request.value)
                if not math.isfinite(value):
                    raise ValueError
                value = max(0.0, value)
            except (TypeError, ValueError) as exc:
                raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "Seek position must be a finite number") from exc
            await self._command("seekTo", value)
        elif action == "volume":
            try:
                value = float(request.value)
                if not math.isfinite(value):
                    raise ValueError
                value = max(0, min(100, value))
            except (TypeError, ValueError) as exc:
                raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "Volume must be a finite number from 0 to 100") from exc
            await self._command("setVolume", value)
        elif action in ("like", "unlike"):
            details = ((self.last_state or {}).get("video") or {})
            is_liked = details.get("likeStatus") == 2
            if is_liked != (action == "like"):
                await self._command("toggleLike")
        elif action == "shuffle":
            if request.value not in ("on", "off"):
                raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "Shuffle must be on or off")
            queue = (((self.last_state or {}).get("player") or {}).get("queue") or {})
            if bool(queue.get("shuffleEnabled")) != (request.value == "on"):
                await self._command("shuffle")
        elif action == "repeat":
            repeat_modes = {"off": 0, "context": 1, "track": 2}
            if request.value not in repeat_modes:
                raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "Repeat must be off, context or track")
            await self._command("repeatMode", repeat_modes[request.value])
        else:
            raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, f"Unsupported control: {action}")

    async def music_get_queue(self, request: MusicQueueRequest) -> MusicQueue:
        if request.session_key != SESSION_KEY:
            raise MusicRefusal(MusicErrorCode.NO_ACTIVE_DEVICE, "YouTube Music Desktop session is not available")
        if not await asyncio.to_thread(self.client.refresh_token):
            raise MusicRefusal(MusicErrorCode.AUTH, "Authorize this plugin with YTMD Companion API")
        if self.last_state is None:
            raise MusicRefusal(MusicErrorCode.NO_ACTIVE_DEVICE, "YTMD has no available player state")
        queue_data = (((self.last_state.get("player") or {}).get("queue")) or {})
        raw_items = queue_data.get("items") or []
        limit = max(1, min(int(request.limit), 50))
        current = int(queue_data.get("selectedItemIndex", -1))
        start = 0
        if len(raw_items) > limit:
            if 0 <= current < len(raw_items):
                start = max(0, min(current - limit // 2, len(raw_items) - limit))
            else:
                start = max(0, len(raw_items) - limit)
        items: list[MusicItem] = []
        current_index = -1
        for raw_index in range(start, min(start + limit, len(raw_items))):
            item = _queue_item(raw_items[raw_index])
            if item is None:
                continue
            if raw_index == current:
                current_index = len(items)
            items.append(item)
        return MusicQueue(items=items, current_index=current_index)

    async def music_play(self, request: MusicPlayRequest) -> MusicPlayed:
        if request.service_id and request.service_id != SERVICE_ID:
            raise MusicRefusal(MusicErrorCode.NOT_FOUND, "This item belongs to a different music service")
        if request.session_key and request.session_key != SESSION_KEY:
            raise MusicRefusal(MusicErrorCode.NO_ACTIVE_DEVICE, "YouTube Music Desktop session is not available")
        if request.kind and request.kind != "track":
            raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "YouTube Music playback currently supports tracks only")
        if not await asyncio.to_thread(self.client.refresh_token):
            raise MusicRefusal(MusicErrorCode.AUTH, "Authorize this plugin with YTMD Companion API")
        video_id = request.item_ref
        item: MusicItem | None = None
        if not video_id and request.query:
            found = await self.music_search(MusicSearchRequest(query=request.query, limit=1))
            if not found:
                raise MusicRefusal(MusicErrorCode.NOT_FOUND, "No matching YouTube Music track was found")
            item = found[0]
            video_id = item.item_ref
        if not video_id:
            raise MusicRefusal(MusicErrorCode.NOT_FOUND, "Choose a track or provide a search query")
        if request.mode == "now":
            await self._command("changeVideo", {"videoId": video_id})
        elif request.mode in ("next", "end"):
            queue = (((self.last_state or {}).get("player") or {}).get("queue") or {})
            entries = queue.get("items") or []
            current = int(queue.get("selectedItemIndex", -1))
            index = current + 1 if request.mode == "next" and current >= 0 else len(entries)
            await self._command("queueAdd", {"videoId": video_id, "index": max(0, index)})
        else:
            raise MusicRefusal(MusicErrorCode.NOT_SUPPORTED, "Playback mode must be now, next or end")
        if item is None:
            item = MusicItem(item_ref=video_id, kind="track", title=video_id, service_id=SERVICE_ID)
        return MusicPlayed(item=item, session_key=SESSION_KEY)


if __name__ == "__main__":
    YouTubeMusicDesktop().run()
