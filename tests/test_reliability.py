"""Jawaban yang tidak sampai, header jawaban, dan metode yang dilengkapi kemudian."""

from __future__ import annotations

import email.utils
import json
import socket
import threading
import time
import urllib.error

import pytest
from fake_transport import FakeTransport
from transppob import ApiError, Client, NetworkError, NetworkTimeoutError
from transppob.transport import HttpResponse

ORDER = {"reference": "r1", "product_code": "TSEL10", "customer_inputs": {"customer_no": "081234567890"}}


def _serve(reply: bytes, hold: float = 0) -> str:
    """Server satu koneksi: membaca permintaan, menahan sebentar, membalas `reply`, lalu menutup."""
    srv = socket.create_server(("127.0.0.1", 0))

    def run() -> None:
        conn, _ = srv.accept()
        with conn, srv:
            conn.recv(65536)
            time.sleep(hold)
            conn.sendall(reply)

    threading.Thread(target=run, daemon=True).start()
    return f"http://127.0.0.1:{srv.getsockname()[1]}/v1"


def test_sambungan_putus_menjadi_network_error_dan_tetap_url_error() -> None:
    with pytest.raises(NetworkError) as exc:
        Client("k", base_url=_serve(b"")).create_order(ORDER)
    assert isinstance(exc.value, urllib.error.URLError) and not exc.value.timed_out


def test_server_tidak_ada() -> None:
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    with pytest.raises(NetworkError):
        Client("k", base_url=f"http://127.0.0.1:{port}/v1").get_balance()


def test_jawaban_terpotong_menjadi_network_error() -> None:
    with pytest.raises(NetworkError):
        Client("k", base_url=_serve(b"HTTP/1.1 202 Accepted\r\nContent-Length: 500\r\n\r\n{")).create_order(ORDER)


def test_batas_waktu_ditandai_dan_tetap_timeout_error() -> None:
    with pytest.raises(NetworkTimeoutError) as exc:
        Client("k", base_url=_serve(b"", hold=0.5), timeout_seconds=0.1).create_order(ORDER)
    assert isinstance(exc.value, socket.timeout) and isinstance(exc.value, NetworkError) and exc.value.timed_out


def test_galat_api_bukan_network_error_negatif() -> None:
    body = json.dumps({"error": {"code": "rate_limited", "message": "x", "request_id": "r"}}).encode()
    head = f"HTTP/1.1 429 Too Many\r\nRetry-After: 7\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode()
    with pytest.raises(ApiError) as exc:
        Client("k", base_url=_serve(head + body)).get_balance()
    assert exc.value.code == "rate_limited" and exc.value.retry_after_seconds == 7


@pytest.mark.parametrize("value,want", [("12", 12), (email.utils.formatdate(time.time() - 60, usegmt=True), 0), ("ngawur", None), (None, None)])
def test_retry_after(value, want) -> None:
    headers = {"retry-after": value} if value else {}
    t = FakeTransport(429, {"error": {"code": "rate_limited", "message": "x", "request_id": "r"}}, headers=headers)
    with pytest.raises(ApiError) as exc:
        Client("k", transport=t).get_balance()
    assert exc.value.retry_after_seconds == want


def test_etag_dan_replayed() -> None:
    t = FakeTransport(200, {"data": []}, headers={"etag": '"v1"', "idempotent-replayed": "true"})
    c = Client("k", transport=t)
    tree = c.get_catalog_tree()
    assert tree is not None and tree["etag"] == '"v1"'
    c.get_catalog_tree(if_none_match=tree["etag"])
    assert t.last_headers["If-None-Match"] == '"v1"'
    assert c.create_order(ORDER)["replayed"] is True
    assert "replayed" not in Client("k", transport=FakeTransport(202, {"data": {}})).create_order(ORDER)


def test_transport_lama_tanpa_headers_tetap_jalan() -> None:
    class Old:
        def send(self, *_: object) -> HttpResponse:
            return HttpResponse(status=200, content_type="application/json", body="{}")

    assert Client("k", transport=Old()).get_balance() == {}


def test_filter_boolean_dikirim_true_false() -> None:
    t = FakeTransport(200, {"data": []})
    Client("k", base_url="https://x/v1", transport=t).search_products("a", {"available": True, "facets": False, "limit": 1})
    assert t.last_url == "https://x/v1/catalog/products?q=a&available=true&facets=false&limit=1"


@pytest.mark.parametrize(
    "call,method,path",
    [
        (lambda c: c.find_orders_by_reference("INV-1"), "GET", "/orders?reference=INV-1"),
        (lambda c: c.create_check({"product_code": "CDANA"}, "k1"), "POST", "/checks"),
        (lambda c: c.get_check("chk_1"), "GET", "/checks/chk_1"),
        (lambda c: c.cancel_topup("top_1"), "POST", "/topups/top_1/cancel"),
        (lambda c: c.resend_failed_webhooks("whe_1"), "POST", "/webhook-endpoints/whe_1/resend-failed"),
        (lambda c: c.list_balance_movements({"type": "refund"}), "GET", "/balance/movements?type=refund"),
    ],
)
def test_metode_memanggil_alamat_yang_benar(call, method, path) -> None:
    t = FakeTransport(200, {"data": []})
    call(Client("k", base_url="https://x/v1", transport=t))
    assert (t.last_method, t.last_url) == (method, "https://x/v1" + path)


def test_create_transaction_wajib_idempotency_key_negatif() -> None:
    with pytest.raises(TypeError):
        Client("k", transport=FakeTransport(200, {})).create_transaction({"quote_id": "q"})  # type: ignore[call-arg]
