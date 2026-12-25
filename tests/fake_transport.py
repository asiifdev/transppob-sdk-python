from __future__ import annotations

import json
from typing import Any, Optional

from transppob.transport import HttpResponse


class FakeTransport:
    def __init__(self, status: int, body: Any, content_type: str = "application/json", headers: Optional[dict[str, str]] = None) -> None:
        if body is None:
            encoded = ""
        elif isinstance(body, str):
            encoded = body
        else:
            encoded = json.dumps(body)
        self._response = HttpResponse(status=status, content_type=content_type, body=encoded, headers=headers or {})
        self.calls = 0
        self.last_method = ""
        self.last_url = ""
        self.last_headers: dict[str, str] = {}
        self.last_body: Optional[bytes] = None

    def send(self, method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout_seconds: float) -> HttpResponse:
        self.calls += 1
        self.last_method = method
        self.last_url = url
        self.last_headers = headers
        self.last_body = body
        return self._response
