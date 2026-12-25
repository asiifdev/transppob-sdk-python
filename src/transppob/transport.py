from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Optional, Protocol


@dataclass
class HttpResponse:
    status: int
    content_type: str
    body: str
    # Nama header huruf kecil. Boleh kosong pada transport buatan sendiri.
    headers: dict[str, str] = field(default_factory=dict)


class Transport(Protocol):
    def send(self, method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout_seconds: float) -> HttpResponse: ...


class UrllibTransport:
    """Transport baku memakai `urllib` (stdlib, tanpa dependensi pihak ketiga)."""

    def send(self, method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout_seconds: float) -> HttpResponse:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as res:
                return HttpResponse(status=res.status, content_type=res.headers.get("content-type", ""), body=res.read().decode("utf-8"), headers={k.lower(): v for k, v in res.headers.items()})
        except urllib.error.HTTPError as e:
            # Respons galat (4xx/5xx) datang lewat HTTPError di urllib, bukan sebagai respons biasa.
            found = {k.lower(): v for k, v in e.headers.items()} if e.headers else {}
            return HttpResponse(status=e.code, content_type=found.get("content-type", ""), body=e.read().decode("utf-8", "replace"), headers=found)
