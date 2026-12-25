from __future__ import annotations

import socket
import urllib.error
from typing import Any, Optional


class ApiError(Exception):
    """Galat dari API TransPPOB (HTTP non-2xx dengan badan berbentuk {"error": {"code": ...}}).

    `code` adalah string stabil dari kontrak (mis. "insufficient_balance", "price_changed") -- pakai itu
    untuk percabangan logika, jangan mengandalkan `message` (bahasa manusia, bisa berubah).
    """

    def __init__(self, status: int, body: dict[str, Any], retry_after_seconds: Optional[int] = None) -> None:
        error = body["error"]
        super().__init__(error["message"])
        self.status = status
        self.code: str = error["code"]
        self.message: str = error["message"]
        self.request_id: str = error["request_id"]
        self.details: list[Any] = error.get("details", [])
        self.doc_url: Optional[str] = error.get("doc_url")
        # Jeda yang diminta server (header Retry-After), dalam detik. Ada pada 429 dan sebagian 503.
        self.retry_after_seconds = retry_after_seconds


class NetworkError(urllib.error.URLError):
    """Jawaban tidak sampai: DNS, sambungan putus, atau batas waktu.

    HASILNYA BELUM DIKETAHUI, permintaan bisa saja sudah diproses. Ulangi dengan isi dan `reference` /
    `idempotency_key` yang sama; jangan membuat yang baru.
    """

    timed_out = False


class NetworkTimeoutError(NetworkError, socket.timeout):  # socket.timeout = TimeoutError sejak Python 3.10
    """NetworkError karena batas waktu habis."""

    timed_out = True


class UnexpectedResponseError(Exception):
    """Dilempar saat respons tidak bisa diuraikan sebagai JSON {"error": ...} yang valid."""

    def __init__(self, status: int, body_text: str) -> None:
        super().__init__(f"respons tak terduga (HTTP {status}), bukan badan galat API yang dikenal")
        self.status = status
        self.body_text = body_text
