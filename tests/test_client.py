from __future__ import annotations

import json

import pytest
from fake_transport import FakeTransport
from transppob import ApiError, Client, UnexpectedResponseError


def test_menolak_dibuat_tanpa_api_key() -> None:
    with pytest.raises(ValueError, match="api_key wajib"):
        Client("")


def test_mengirim_authorization_bearer_dan_body_json_pada_create_order_positif() -> None:
    transport = FakeTransport(202, {"data": {"id": "ord_1", "status": "pending"}})
    client = Client("sk_test_abc", transport=transport)

    res = client.create_order({"reference": "ref1", "product_code": "p1", "customer_inputs": {"customer_no": "0812"}})

    assert res["data"]["id"] == "ord_1"
    assert transport.calls == 1
    assert transport.last_url == "https://api.transppob.asia/v1/orders"
    assert transport.last_method == "POST"
    assert transport.last_headers["Authorization"] == "Bearer sk_test_abc"
    assert transport.last_headers["Content-Type"] == "application/json"
    assert json.loads(transport.last_body) == {"reference": "ref1", "product_code": "p1", "customer_inputs": {"customer_no": "0812"}}


def test_membangun_query_string_dengan_benar_pada_search_products_positif() -> None:
    transport = FakeTransport(200, {"data": [], "meta": {}})
    client = Client("sk_test_abc", base_url="https://example.test/v1", transport=transport)

    client.search_products("pulsa telkomsel", {"limit": 10, "cursor": "abc"})

    assert transport.last_url == "https://example.test/v1/catalog/products?q=pulsa+telkomsel&limit=10&cursor=abc"


def test_melempar_api_error_saat_server_membalas_badan_error_negatif() -> None:
    transport = FakeTransport(409, {"error": {"code": "price_changed", "message": "Harga sudah berubah.", "request_id": "req_1"}})
    client = Client("sk_test_abc", transport=transport)

    with pytest.raises(ApiError) as exc_info:
        client.create_order({"reference": "r", "product_code": "p", "customer_inputs": {}})

    assert exc_info.value.status == 409
    assert exc_info.value.code == "price_changed"
    assert exc_info.value.request_id == "req_1"
    assert str(exc_info.value) == "Harga sudah berubah."


def test_melempar_unexpected_response_error_saat_badan_bukan_json_negatif() -> None:
    transport = FakeTransport(502, "<html>502 bad gateway</html>")
    client = Client("sk_test_abc", transport=transport)

    with pytest.raises(UnexpectedResponseError):
        client.get_balance()


def test_mengirim_header_idempotency_key_saat_diberikan_positif() -> None:
    transport = FakeTransport(201, {"data": {"quote_id": "q1"}})
    client = Client("sk_test_abc", transport=transport)

    client.create_quote({"product_code": "pln-pasca", "customer_inputs": {"customer_no": "123"}}, "idem-1")

    assert transport.last_headers["Idempotency-Key"] == "idem-1"


def test_tidak_mengirim_header_idempotency_key_bila_tidak_diberikan_negatif() -> None:
    transport = FakeTransport(201, {"data": {}})
    client = Client("sk_test_abc", transport=transport)

    client.create_transaction({"product_code": "p1", "customer_inputs": {}})

    assert "Idempotency-Key" not in transport.last_headers


def test_mengirim_if_none_match_dan_mengembalikan_none_pada_304_positif() -> None:
    transport = FakeTransport(304, None)
    client = Client("sk_test_abc", transport=transport)

    result = client.get_catalog_tree(if_none_match='W/"abc"')

    assert result is None
    assert transport.last_headers["If-None-Match"] == 'W/"abc"'


def test_mengembalikan_none_pada_delete_webhook_endpoint_204_positif() -> None:
    transport = FakeTransport(204, None)
    client = Client("sk_test_abc", transport=transport)

    client.delete_webhook_endpoint("whe_1")

    assert transport.last_url == "https://api.transppob.asia/v1/webhook-endpoints/whe_1"
    assert transport.last_method == "DELETE"


def test_update_webhook_endpoint_memakai_patch_positif() -> None:
    transport = FakeTransport(200, {"data": {"id": "whe_1", "status": "disabled"}})
    client = Client("sk_test_abc", transport=transport)

    client.update_webhook_endpoint("whe_1", {"status": "disabled"})

    assert transport.last_method == "PATCH"
    assert json.loads(transport.last_body) == {"status": "disabled"}


def test_report_transactions_mengembalikan_string_mentah_saat_csv_positif() -> None:
    csv = "id,status\ntrx_1,success\n"
    transport = FakeTransport(200, csv, content_type="text/csv; charset=utf-8")
    client = Client("sk_test_abc", transport=transport)

    result = client.report_transactions({"format": "csv"})

    assert result == csv


def test_id_mengandung_slash_di_escape_penuh_bukan_menambah_segmen_path_negatif() -> None:
    transport = FakeTransport(200, {"data": {"id": "a/b"}})
    client = Client("sk_test_abc", transport=transport)

    client.get_order("a/b")

    assert transport.last_url == "https://api.transppob.asia/v1/orders/a%2Fb"


def test_report_transactions_melempar_unexpected_response_error_saat_csv_galat_negatif() -> None:
    transport = FakeTransport(500, "internal error", content_type="text/csv; charset=utf-8")
    client = Client("sk_test_abc", transport=transport)

    with pytest.raises(UnexpectedResponseError):
        client.report_transactions({"format": "csv"})


def test_offers_dan_endpoint_modular_positif() -> None:
    transport = FakeTransport(200, {"data": [], "meta": {"catalog_version": 1}})
    client = Client("sk_test_abc", base_url="https://example.test/v1", transport=transport)

    client.list_offers({"q": "flash", "category": "data"})
    assert transport.last_url == "https://example.test/v1/offers?q=flash&category=data"

    client.get_offer("TSEL/10K")
    assert transport.last_url == "https://example.test/v1/offers/TSEL%2F10K"

    client.list_data_offers({"min_quota_mb": 2000, "network_gen": "4g"})
    assert transport.last_url == "https://example.test/v1/data/offers?min_quota_mb=2000&network_gen=4g"

    client.list_game_offers({"currency": "diamond", "server_region": "brazil"})
    assert transport.last_url == "https://example.test/v1/games/offers?currency=diamond&server_region=brazil"

    client.list_pulsa_offers()
    assert transport.last_url == "https://example.test/v1/pulsa/offers"

    client.list_voice_sms_offers()
    assert transport.last_url == "https://example.test/v1/voice-sms/offers"

    client.list_gift_voucher_offers()
    assert transport.last_url == "https://example.test/v1/gift-vouchers/offers"

    client.list_tv_offers()
    assert transport.last_url == "https://example.test/v1/tv/offers"

    client.list_bill_offers()
    assert transport.last_url == "https://example.test/v1/bills/offers"

    client.list_check_offers()
    assert transport.last_url == "https://example.test/v1/checks/offers"


def test_offers_negatif_dan_304() -> None:
    transport_304 = FakeTransport(304, None)
    c1 = Client("sk_test_abc", transport=transport_304)
    assert c1.list_data_offers(if_none_match='"etag-1"') is None
    assert transport_304.last_headers["If-None-Match"] == '"etag-1"'

    transport_404 = FakeTransport(404, {"error": {"code": "not_found", "message": "Penawaran tidak ditemukan.", "request_id": "req_404"}})
    c2 = Client("sk_test_abc", transport=transport_404)
    with pytest.raises(ApiError) as exc_info:
        c2.get_offer("TIDAK-ADA")
    assert exc_info.value.status == 404
    assert exc_info.value.code == "not_found"

    with pytest.raises(ValueError, match="module tidak valid"):
        c2.list_category_offers("bad/module")


def test_create_complaint_mengirim_satu_alasan_positif() -> None:
    transport = FakeTransport(200, {"data": [{"transaction_id": "txn_1", "outcome": "created"}]})
    client = Client("sk_test_abc", transport=transport)

    res = client.create_complaint({"transaction_ids": ["txn_1"], "reason": "not_received"})

    assert res["data"][0]["outcome"] == "created"
    assert transport.last_method == "POST"
    assert transport.last_url == "https://api.transppob.asia/v1/complaints"
    assert json.loads(transport.last_body) == {"transaction_ids": ["txn_1"], "reason": "not_received"}


def test_confirm_complaint_delivered_galat_negatif() -> None:
    transport = FakeTransport(409, {"error": {"code": "invalid_state", "message": "Tidak bisa.", "request_id": "req_3"}})
    client = Client("sk_test_abc", transport=transport)

    with pytest.raises(ApiError) as exc_info:
        client.confirm_complaint_delivered("cmp_1")

    assert exc_info.value.code == "invalid_state"
    assert transport.last_url == "https://api.transppob.asia/v1/complaints/cmp_1/confirm-delivered"
