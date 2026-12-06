"""Resolve public live radio transports using the services' normal sessions."""

import base64
import json
import re
import secrets
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


class RadioError(RuntimeError):
    """An actionable message safe to display (no session tokens or URLs)."""


@dataclass(frozen=True)
class Station:
    service: str
    id: str
    name: str
    url: str = ""

    @classmethod
    def parse(cls, value):
        service, identifier = value.get("service"), value.get("id", "")
        if service not in ("radiko", "jcba", "direct") or not isinstance(identifier, str):
            raise ValueError("不明なラジオ局です。")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identifier):
            raise ValueError("ラジオ局のIDが不正です。")
        name = value.get("name", identifier)
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise ValueError("ラジオ局名が不正です。")
        url = value.get("url", "")
        if service == "direct":
            validate_url(url)
        return cls(service, identifier, name.strip(), url)


def validate_url(url, schemes=("https", "http")):
    if not isinstance(url, str) or any(ord(c) < 32 for c in url):
        raise RadioError("配信URLが不正です。")
    parsed = urlsplit(url)
    if parsed.scheme not in schemes or not parsed.hostname or parsed.username or parsed.password:
        raise RadioError("配信URLが不正です。")
    return url


@dataclass
class RadioStream:
    url: str
    headers: dict = field(default_factory=dict, repr=False)
    token: str = field(default="", repr=False)
    websocket: bool = False
    area: str = ""


def fetch(url, headers=None):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    try:
        with urlopen(request, timeout=10) as response:
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise RadioError("配信情報が大きすぎます。")
            return data.decode("utf-8"), response.headers
    except HTTPError as error:
        raise RadioError(f"配信サービスに接続できません（HTTP {error.code}）。") from None
    except (OSError, UnicodeError):
        raise RadioError("配信サービスに接続できません。ネット接続を確認してください。") from None


def resolve_radiko(station):
    # The public HTML5 client's challenge, as used by Streamlink and yt-dlp.
    # auth2 determines the actual listening area; no requested-area override.
    headers = {"X-Radiko-App": "pc_html5", "X-Radiko-App-Version": "0.0.1",
               "X-Radiko-Device": "pc", "X-Radiko-User": "dummy_user"}
    _, challenge = fetch("https://radiko.jp/v2/api/auth1", headers)
    try:
        token = challenge["X-Radiko-AuthToken"]
        offset, length = int(challenge["X-Radiko-KeyOffset"]), int(challenge["X-Radiko-KeyLength"])
        key = b"bcd151073c03b352e1ef2fd66c32209da9ca0afa"
        if not token or offset < 0 or length <= 0 or offset + length > len(key):
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise RadioError("radikoの認証形式が変更されています。") from None
    headers.update({"X-Radiko-AuthToken": token,
                    "X-Radiko-PartialKey": base64.b64encode(key[offset:offset + length]).decode()})
    area_text, _ = fetch("https://radiko.jp/v2/api/auth2", headers)
    area = area_text.strip().split(",")[0]
    if not re.fullmatch(r"JP(?:[1-9]|[1-3][0-9]|4[0-7])", area):
        raise RadioError("radikoの聴取エリアを確認できませんでした。")
    directory, _ = fetch(f"https://radiko.jp/v3/station/list/{area}.xml")
    allowed = {e.findtext("id") for e in ET.fromstring(directory).findall("station")}
    if station.id not in allowed:
        raise RadioError("この局は回線のradiko聴取エリア外です。地域内の局かJCBAを選択してください。")
    query = urlencode({"station_id": station.id, "l": 15,
                       "lsid": secrets.token_hex(16), "type": "b"})
    # Current public live endpoint; unlike time-free, this starts at live time.
    url = "https://alliance-stream-radiko.smartstream.ne.jp/so/playlist.m3u8?" + query
    audio_headers = {"X-Radiko-AuthToken": token, "X-Radiko-AreaId": area}
    playlist, _ = fetch(url, audio_headers)
    if not playlist.lstrip().startswith("#EXTM3U"):
        raise RadioError("radikoからライブ配信を取得できませんでした。")
    return RadioStream(url, audio_headers, area=area)


def resolve_community(station):
    # Parameters/subprotocol from the official JCBA player-ui.min.js.
    query = urlencode({"station": station.id, "channel": 0, "quality": "high", "burst": 5})
    body, _ = fetch("https://www.jcbasimul.com/api/select_stream?" + query,
                    {"Referer": f"https://www.jcbasimul.com/{station.id}/rawplayer"})
    response = json.loads(body)
    if response.get("code") != 200:
        raise RadioError("このコミュニティFMは現在配信を利用できません。別の局を選択してください。")
    url, token = response.get("location"), response.get("token")
    validate_url(url, ("wss",))
    if not isinstance(token, str) or not token:
        raise RadioError("コミュニティFMの配信形式が変更されています。")
    return RadioStream(url, token=token, websocket=True)


def resolve(station):
    if station.service == "radiko":
        return resolve_radiko(station)
    if station.service == "jcba":
        return resolve_community(station)
    return RadioStream(validate_url(station.url))
