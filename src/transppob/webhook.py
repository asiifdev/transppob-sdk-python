from __future__ import annotations

import hashlib
import hmac
import time
from typing import Union


def verify_webhook_signature(header: str, raw_body: Union[bytes, str], secret: str, tolerance_seconds: int = 300) -> bool:
    """Verifikasi tanda tangan webhook TransPPOB (lihat bagian "Webhook" di openapi.yaml).

    header = isi header `X-PPOB-Signature`, format `t=<unix>,v1=<hex>[,v1=<hex lain>]`
             (lebih dari satu v1 muncul saat secret sedang dirotasi; cocok dengan salah satu sudah cukup).
    raw_body = isi mentah permintaan SEBELUM di-parse -- bukan hasil decode+encode ulang.
    secret = secret webhook endpoint Anda (ditampilkan sekali saat POST /webhook-endpoints).
    tolerance_seconds = batas selisih waktu wajar (baku 300 dtk / 5 menit, sesuai dokumentasi API).
    """
    t_raw: str | None = None
    v1s: list[str] = []
    for piece in header.split(","):
        key, _, value = piece.strip().partition("=")
        if key == "v1":
            v1s.append(value)
        elif key == "t":
            t_raw = value

    if not t_raw or not v1s or not t_raw.lstrip("-").isdigit():
        return False
    if abs(time.time() - int(t_raw)) > tolerance_seconds:
        return False

    body = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    expected = hmac.new(secret.encode("utf-8"), f"{t_raw}.".encode("utf-8") + body, hashlib.sha256).hexdigest()

    return any(hmac.compare_digest(expected, candidate) for candidate in v1s)
