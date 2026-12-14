from __future__ import annotations

import hashlib
import hmac
import json
import time

from transppob import verify_webhook_signature

SECRET = "whsec_contoh_rahasia"
BODY = json.dumps({"id": "evt_1", "type": "transaction.success"})


def sign(t: int, secret: str, raw: str) -> str:
    return hmac.new(secret.encode(), f"{t}.".encode() + raw.encode(), hashlib.sha256).hexdigest()


def test_menerima_tanda_tangan_valid_dalam_toleransi_waktu_positif() -> None:
    t = int(time.time())
    header = f"t={t},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY, SECRET) is True


def test_menerima_raw_body_berupa_bytes_bukan_cuma_string_positif() -> None:
    t = int(time.time())
    header = f"t={t},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY.encode("utf-8"), SECRET) is True


def test_menerima_salah_satu_dari_beberapa_v1_saat_rotasi_secret_positif() -> None:
    t = int(time.time())
    old_secret = "whsec_lama"
    header = f"t={t},v1={sign(t, old_secret, BODY)},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY, SECRET) is True


def test_menolak_tanda_tangan_yang_salah_negatif() -> None:
    t = int(time.time())
    header = f"t={t},v1={sign(t, 'secret_salah', BODY)}"
    assert verify_webhook_signature(header, BODY, SECRET) is False


def test_menolak_timestamp_kedaluwarsa_di_luar_toleransi_negatif() -> None:
    t = int(time.time()) - 400
    header = f"t={t},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY, SECRET) is False


def test_menerima_timestamp_lama_bila_toleransi_diperlonggar_positif() -> None:
    t = int(time.time()) - 400
    header = f"t={t},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY, SECRET, tolerance_seconds=500) is True


def test_menolak_header_tanpa_t_atau_tanpa_v1_negatif() -> None:
    assert verify_webhook_signature("v1=abcd", BODY, SECRET) is False
    assert verify_webhook_signature(f"t={int(time.time())}", BODY, SECRET) is False
    assert verify_webhook_signature("", BODY, SECRET) is False


def test_tidak_melempar_dan_menolak_saat_v1_bukan_hex_valid_negatif() -> None:
    t = int(time.time())
    assert verify_webhook_signature(f"t={t},v1=zz", BODY, SECRET) is False
    assert verify_webhook_signature(f"t={t},v1=deadbeef", BODY, SECRET) is False


def test_menolak_bila_body_diubah_sedikit_pun_negatif() -> None:
    t = int(time.time())
    header = f"t={t},v1={sign(t, SECRET, BODY)}"
    assert verify_webhook_signature(header, BODY + " ", SECRET) is False
