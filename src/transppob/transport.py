from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional, Protocol


@dataclass
class HttpResponse:
    status: int
    content_type: str
    body: str


class Transport(Protocol):
    def send(self, method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout_seconds: float) -> HttpResponse: ...


class UrllibTransport:
    """Transport baku memakai `urllib` (stdlib, tanpa dependensi pihak ketiga)."""

    def send(self, method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout_seconds: float) -> HttpResponse:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as res:
                return HttpResponse(status=res.status, content_type=res.headers.get("content-type", ""), body=res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # Respons galat (4xx/5xx) datang lewat HTTPError di urllib, bukan sebagai respons biasa.
            return HttpResponse(status=e.code, content_type=e.headers.get("content-type", "") if e.headers else "", body=e.read().decode("utf-8"))
