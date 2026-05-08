"""Web page extractor — HTML content extraction.

Uses ``requests`` + ``beautifulsoup4`` to fetch and parse web pages.  If
neither is available the extractor falls back to returning an empty list.

The extractor attempts to extract the main article text by looking for
common semantic tags (``article``, ``main``) and falling back to all
paragraphs.

Security: outbound URLs are validated against a private/loopback IP
blocklist to prevent SSRF (e.g. AWS metadata, internal services).
"""
from __future__ import annotations

import ipaddress
import logging
import os
import socket
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from neuralmem.multimodal.base import BaseMultimodalExtractor, ExtractionResult

if TYPE_CHECKING:
    from collections.abc import Sequence

# IP 网段黑名单 —— 任何 DNS 解析落到这里的 host 都被拒绝
_BLOCKED_NETS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # link-local (AWS metadata)
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_url_safe(url: str) -> bool:
    """Return True iff url is http/https and resolves to a public IP."""
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.hostname
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        for net in _BLOCKED_NETS:
            if ip in net:
                return False
    return True

_logger = logging.getLogger(__name__)

# Graceful dependency checks ------------------------------------------------
try:
    import requests  # type: ignore[import-untyped]

    _HAS_REQUESTS = True
except ImportError:
    requests = None  # type: ignore[misc]
    _HAS_REQUESTS = False

try:
    from bs4 import BeautifulSoup  # type: ignore[import-untyped]

    _HAS_BS4 = True
except ImportError:
    BeautifulSoup = None  # type: ignore[misc]
    _HAS_BS4 = False


class WebExtractor(BaseMultimodalExtractor):
    """Extract readable text from web pages.

    Args:
        max_chunk_size: Maximum characters per returned chunk.
        timeout: HTTP request timeout in seconds. Defaults to ``30``.
        user_agent: User-Agent string for requests.
    """

    def __init__(
        self,
        max_chunk_size: int = 4096,
        *,
        timeout: float = 30.0,
        user_agent: str = "NeuralMemBot/1.0",
    ) -> None:
        super().__init__(max_chunk_size)
        self.timeout = timeout
        self.user_agent = user_agent

        if not _HAS_REQUESTS:
            _logger.warning(
                "requests is not installed. "
                "WebExtractor will be unable to fetch remote URLs."
            )
        if not _HAS_BS4:
            _logger.warning(
                "beautifulsoup4 is not installed. "
                "WebExtractor will be unable to parse HTML."
            )

    def extract(self, path_or_bytes: str | os.PathLike[str] | bytes) -> ExtractionResult:
        """Extract text from a URL or raw HTML bytes.

        Args:
            path_or_bytes: A fully-qualified URL (``https://...``) or raw
                HTML bytes.

        Returns:
            List of text chunks extracted from the page.
        """
        if isinstance(path_or_bytes, bytes):
            html = path_or_bytes.decode("utf-8", errors="replace")
        else:
            url = str(path_or_bytes)
            if url.startswith("http://") or url.startswith("https://"):
                html = self._fetch(url)
            else:
                # Treat as local file path containing HTML
                html = self._read_text(url)

        if not html:
            return []

        text = self._parse_html(html)
        return self._chunk_text(text) if text else []

    # ------------------------------------------------------------------ #
    # HTTP fetch
    # ------------------------------------------------------------------ #

    def _fetch(self, url: str) -> str:
        """Fetch HTML from a remote URL.

        SSRF guard: refuses non-http(s) schemes and any host that resolves
        to a private / loopback / link-local IP.
        """
        if not _HAS_REQUESTS or requests is None:
            _logger.warning("requests is not installed; cannot fetch %s", url)
            return ""
        if not _is_url_safe(url):
            _logger.warning(
                "Refusing unsafe URL (non-http scheme or private IP): %s", url,
            )
            return ""

        try:
            headers = {"User-Agent": self.user_agent}
            resp = requests.get(url, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            _logger.warning("Failed to fetch %s: %s", url, exc)
            return ""

    # ------------------------------------------------------------------ #
    # HTML parsing
    # ------------------------------------------------------------------ #

    def _parse_html(self, html: str) -> str:
        """Parse HTML and return clean article text."""
        if not _HAS_BS4 or BeautifulSoup is None:
            # Very naive fallback: strip tags with regex
            import re

            text = re.sub(r"<[^>]+>", " ", html)
            return " ".join(text.split())

        try:
            soup = BeautifulSoup(html, "html.parser")

            # Remove script / style / nav / footer / aside elements
            for tag_name in ("script", "style", "nav", "footer", "aside", "header"):
                for tag in soup.find_all(tag_name):
                    tag.decompose()

            # Try semantic containers first
            for selector in ("article", "main", "[role='main']"):
                container = soup.find(selector)
                if container:
                    text = container.get_text(separator="\n", strip=True)
                    if len(text) > 200:
                        return text

            # Fallback: all paragraphs
            paragraphs = soup.find_all("p")
            texts = [p.get_text(strip=True) for p in paragraphs if len(p.get_text(strip=True)) > 20]
            return "\n\n".join(texts)
        except Exception as exc:
            _logger.warning("BeautifulSoup parsing failed: %s", exc)
            return ""
