"""Small client for YouTube Music Desktop App's Companion API v1."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urljoin

import requests

APP_ID = "astra_ytmd_controller"
APP_NAME = "Astra YouTube Music Desktop"
APP_VERSION = "0.1.1"
KEYRING_SERVICE = "astra-ytmd-controller"
KEYRING_USER = "companion-api-token"


class YTMDClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = (base_url or os.getenv("YTMD_COMPANION_URL", "http://127.0.0.1:9863")).rstrip("/")
        self.token = token if token is not None else get_saved_token()
        self.http = requests.Session()

    def _url(self, path: str) -> str:
        return urljoin(self.base_url + "/", path.lstrip("/"))

    def refresh_token(self) -> str | None:
        """Pick up credentials created after this plugin process started."""
        saved = get_saved_token()
        if saved:
            self.token = saved
        return self.token

    def state(self) -> dict[str, Any]:
        self.refresh_token()
        response = self.http.get(
            self._url("/api/v1/state"),
            headers={"Authorization": self.token or ""},
            timeout=4,
        )
        response.raise_for_status()
        return response.json()

    def command(self, command: str, data: Any = None) -> None:
        self.refresh_token()
        body: dict[str, Any] = {"command": command}
        if data is not None:
            body["data"] = data
        response = self.http.post(
            self._url("/api/v1/command"),
            json=body,
            headers={"Authorization": self.token or ""},
            timeout=5,
        )
        response.raise_for_status()

    def request_authorization(self) -> str:
        """Run YTMD's documented two-step authorization flow and persist token."""
        response = self.http.post(
            self._url("/api/v1/auth/requestcode"),
            json={"appId": APP_ID, "appName": APP_NAME, "appVersion": APP_VERSION},
            timeout=8,
        )
        response.raise_for_status()
        code = response.json().get("code")
        if not code:
            raise RuntimeError("YTMD did not return an authorization code")

        # YTMD opens its own approval dialog and holds the request for up to 30s.
        response = self.http.post(
            self._url("/api/v1/auth/request"),
            json={"appId": APP_ID, "code": code},
            timeout=40,
        )
        response.raise_for_status()
        token = response.json().get("token")
        if not token:
            raise RuntimeError("YTMD did not return an authorization token")
        save_token(token)
        self.token = token
        return token


def get_saved_token() -> str | None:
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        return None


def save_token(token: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, token)


def artwork_url(thumbnails: Any) -> str:
    if not isinstance(thumbnails, list):
        return ""
    valid = [
        item
        for item in thumbnails
        if isinstance(item, dict)
        and isinstance(item.get("url"), str)
        and item["url"].startswith("https://")
    ]
    if not valid:
        return ""

    def area(item: dict[str, Any]) -> int:
        try:
            return int(item.get("width", 0) or 0) * int(item.get("height", 0) or 0)
        except (TypeError, ValueError):
            return 0

    return max(valid, key=area)["url"]


def duration_seconds(value: Any) -> float:
    try:
        if isinstance(value, (int, float)):
            return max(0.0, float(value))
        parts = [int(part) for part in str(value).split(":")]
        seconds = 0
        for part in parts:
            seconds = seconds * 60 + part
        return float(max(0, seconds))
    except (TypeError, ValueError):
        return 0.0
