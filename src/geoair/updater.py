"""Lightweight GitHub Releases update checker using Python stdlib + QThread."""

from dataclasses import dataclass
import json
import re
import urllib.request

from PySide6.QtCore import QThread, Signal

from .config import APP_VERSION, GITHUB_REPO

_VERSION_RE = re.compile(r"(\d+(?:\.\d+)*)")


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    url: str
    title: str


def parse_version_tuple(tag: str) -> tuple[int, ...]:
    """Parse a release tag or version string (e.g. 'v0.8', '0.7.1') into an integer tuple."""
    if not isinstance(tag, str):
        return ()
    match = _VERSION_RE.search(tag.strip())
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if *latest* represents a strictly newer version than *current*."""
    lat = parse_version_tuple(latest)
    cur = parse_version_tuple(current)
    if not lat or not cur:
        return False
    width = max(len(lat), len(cur))
    lat_padded = lat + (0,) * (width - len(lat))
    cur_padded = cur + (0,) * (width - len(cur))
    return lat_padded > cur_padded


def check_latest_release(
    repo: str = GITHUB_REPO,
    current_version: str = APP_VERSION,
    timeout: float = 4.0,
    opener=None,
) -> UpdateInfo | None:
    """Query GitHub Releases API for the latest stable release.

    Never raises on network errors, timeouts, malformed JSON, or draft/prerelease entries.
    Returns UpdateInfo only when a strictly newer stable version is available.
    """
    try:
        api_url = f"https://api.github.com/repos/{repo}/releases/latest"
        req = urllib.request.Request(
            api_url,
            headers={
                "User-Agent": f"GeoAir-Studio/{current_version}",
                "Accept": "application/vnd.github+json",
            },
        )
        open_fn = opener if opener is not None else urllib.request.urlopen
        try:
            response = open_fn(req, timeout=timeout)
        except TypeError:
            response = open_fn(req)
        with response as resp:
            raw = resp.read()
        if isinstance(raw, bytes):
            text = raw.decode("utf-8", errors="replace")
        else:
            text = str(raw)
        data = json.loads(text)
        if not isinstance(data, dict):
            return None
        if data.get("draft") or data.get("prerelease"):
            return None
        tag = str(data.get("tag_name") or "").strip()
        url = str(data.get("html_url") or "").strip()
        title = str(data.get("name") or tag).strip()
        if not tag or not url or not (url.startswith("https://") or url.startswith("http://")):
            return None
        if not is_newer_version(tag, current_version):
            return None
        parsed = parse_version_tuple(tag)
        version = ".".join(str(p) for p in parsed)
        return UpdateInfo(version=version, tag=tag, url=url, title=title)
    except Exception:
        return None


class UpdateCheckWorker(QThread):
    """Background thread that checks GitHub Releases without blocking the UI."""

    finished_check = Signal(object, bool)

    def __init__(
        self,
        *,
        manual: bool = False,
        repo: str = GITHUB_REPO,
        current_version: str = APP_VERSION,
        timeout: float = 4.0,
        opener=None,
        parent=None,
    ):
        super().__init__(parent)
        self.manual = bool(manual)
        self.repo = repo
        self.current_version = current_version
        self.timeout = float(timeout)
        self.opener = opener

    def run(self):
        info = check_latest_release(
            repo=self.repo,
            current_version=self.current_version,
            timeout=self.timeout,
            opener=self.opener,
        )
        if not self.isInterruptionRequested():
            self.finished_check.emit(info, self.manual)
