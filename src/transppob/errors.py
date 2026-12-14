from __future__ import annotations

from typing import Any, Optional


class ApiError(Exception):
    """Galat dari API TransPPOB (HTTP non-2xx dengan badan berbentuk {"error": {"code": ...}}).

    `code` adalah string stabil dari kontrak (mis. "insufficient_balance", "price_changed") -- pakai itu
    untuk percabangan logika, jangan mengandalkan `message` (bahasa manusia, bisa berubah).
    """

    def __init__(self, status: int, body: dict[str, Any]) -> None:
        error = body["error"]
        super().__init__(error["message"])
        self.status = status
        self.code: str = error["code"]
        self.message: str = error["message"]
        self.request_id: str = error["request_id"]
        self.details: list[Any] = error.get("details", [])
        self.doc_url: Optional[str] = error.get("doc_url")


class UnexpectedResponseError(Exception):
    """Dilempar saat respons tidak bisa diuraikan sebagai JSON {"error": ...} yang valid."""

    def __init__(self, status: int, body_text: str) -> None:
        super().__init__(f"respons tak terduga (HTTP {status}), bukan badan galat API yang dikenal")
        self.status = status
        self.body_text = body_text
