from __future__ import annotations

import email.utils
import http.client
import json
import socket
import time
import urllib.error
import urllib.parse
from typing import Any, Optional, Union, cast

from .errors import ApiError, NetworkError, NetworkTimeoutError, UnexpectedResponseError
from .transport import HttpResponse, Transport, UrllibTransport

DEFAULT_BASE_URL = "https://api.transppob.asia/v1"
DEFAULT_TIMEOUT_SECONDS = 30.0

JsonDict = dict[str, Any]


def _query_value(value: Any) -> Any:
    return ("true" if value else "false") if isinstance(value, bool) else value


def _retry_after(value: Optional[str]) -> Optional[int]:
    """Header Retry-After dalam detik; bentuk tanggal ikut dihitung."""
    if not value:
        return None
    if value.strip().isdigit():
        return int(value)
    parsed = email.utils.parsedate_tz(value)
    return max(0, int(email.utils.mktime_tz(parsed) - time.time())) if parsed else None


class Client:
    """Client resmi TransPPOB API. Satu kunci API = satu environment (sandbox atau live), ditentukan prefix kunci.

    Galat API dilempar sebagai ApiError (status/code/request_id); respons berupa dict Python hasil
    json.loads(body), bentuknya mengikuti skema di openapi/openapi.yaml.
    """

    def __init__(
        self,
        api_key: str,
        base_url: Optional[str] = None,
        transport: Optional[Transport] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        if not api_key:
            raise ValueError("Client: api_key wajib diisi")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._transport = transport or UrllibTransport()
        self._timeout_seconds = timeout_seconds or DEFAULT_TIMEOUT_SECONDS

    def _request(
        self,
        method: str,
        path: str,
        query: Optional[JsonDict] = None,
        body: Optional[JsonDict] = None,
        idempotency_key: Optional[str] = None,
        if_none_match: Optional[str] = None,
    ) -> Union[JsonDict, str, None]:
        url = f"{self._base_url}{path}"
        if query:
            filtered = {k: _query_value(v) for k, v in query.items() if v is not None}
            if filtered:
                url += "?" + urllib.parse.urlencode(filtered)

        headers = {"Authorization": f"Bearer {self._api_key}"}
        encoded_body: Optional[bytes] = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            encoded_body = json.dumps(body).encode("utf-8")
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if if_none_match:
            headers["If-None-Match"] = if_none_match

        try:
            res: HttpResponse = self._transport.send(method, url, headers, encoded_body, self._timeout_seconds)
        except (OSError, http.client.HTTPException) as exc:
            reason = getattr(exc, "reason", None) or exc
            kind = NetworkTimeoutError if isinstance(exc, socket.timeout) or isinstance(reason, socket.timeout) else NetworkError
            raise kind(f"jawaban tidak sampai, hasilnya belum diketahui: {reason}") from exc

        if res.status in (204, 304):
            return None

        if "text/csv" in res.content_type:
            if res.status >= 400:
                raise UnexpectedResponseError(res.status, res.body)
            return res.body

        parsed: Any = None
        if res.body:
            try:
                parsed = json.loads(res.body)
            except json.JSONDecodeError as exc:
                raise UnexpectedResponseError(res.status, res.body) from exc

        if res.status >= 400:
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict) and "code" in parsed["error"]:
                raise ApiError(res.status, parsed, _retry_after(res.headers.get("retry-after")))
            raise UnexpectedResponseError(res.status, res.body)

        if isinstance(parsed, dict):
            if res.headers.get("etag"):
                parsed["etag"] = res.headers["etag"]  # kirim sebagai if_none_match pada panggilan berikutnya
            if res.headers.get("idempotent-replayed") == "true":
                parsed["replayed"] = True
        return parsed

    def _json(
        self,
        method: str,
        path: str,
        query: Optional[JsonDict] = None,
        body: Optional[JsonDict] = None,
        idempotency_key: Optional[str] = None,
    ) -> JsonDict:
        """Untuk endpoint yang -- menurut kontrak -- selalu membalas objek JSON pada 2xx (tak pernah 204/304/csv)."""
        return cast(JsonDict, self._request(method, path, query=query, body=body, idempotency_key=idempotency_key))

    # ---- Katalog ----

    def get_catalog_root(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        result = self._request("GET", "/catalog", query=params, if_none_match=if_none_match)
        return cast(Optional[JsonDict], result)

    def get_catalog_tree(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        result = self._request("GET", "/catalog/tree", query=params, if_none_match=if_none_match)
        return cast(Optional[JsonDict], result)

    def list_categories(self) -> JsonDict:
        return self._json("GET", "/catalog/categories")

    def list_groups(self, category: str, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", f"/catalog/categories/{urllib.parse.quote(category, safe='')}/groups", query=params)

    def list_providers(self, category: str, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", f"/catalog/categories/{urllib.parse.quote(category, safe='')}/providers", query=params)

    def list_variants(self, provider_id: str, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", f"/catalog/providers/{urllib.parse.quote(provider_id, safe='')}/variants", query=params)

    def list_variant_products(self, variant_id: str, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", f"/catalog/variants/{urllib.parse.quote(variant_id, safe='')}/products", query=params)

    def search_products(self, q: str, params: Optional[JsonDict] = None) -> JsonDict:
        """`GET /catalog/products?q=...` -- cara mencari `product_code` untuk dipakai di create_order()."""
        merged = {"q": q, **(params or {})}
        return self._json("GET", "/catalog/products", query=merged)

    def get_product(self, code: str) -> JsonDict:
        return self._json("GET", f"/catalog/products/{urllib.parse.quote(code, safe='')}")

    def resolve_catalog(self, params: JsonDict) -> JsonDict:
        """Mendeteksi provider dari nomor pelanggan (mis. prefiks nomor telepon) pada satu kategori."""
        return self._json("GET", "/catalog/resolve", query=params)

    def resolve_catalog_post(self, input_: JsonDict) -> JsonDict:
        return self._json("POST", "/catalog/resolve", body=input_)

    def list_catalog_changes(self, since_version: int, params: Optional[JsonDict] = None) -> JsonDict:
        merged = {"since_version": since_version, **(params or {})}
        return self._json("GET", "/catalog/changes", query=merged)

    # ---- Penawaran Terstruktur (Tahap 4) ----

    def list_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        result = self._request("GET", "/offers", query=params, if_none_match=if_none_match)
        return cast(Optional[JsonDict], result)

    def get_offer(self, code: str, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        result = self._request("GET", f"/offers/{urllib.parse.quote(code, safe='')}", if_none_match=if_none_match)
        return cast(Optional[JsonDict], result)

    def list_category_offers(
        self, module: str, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None
    ) -> Optional[JsonDict]:
        slug = module.lstrip("/")
        if not slug or "/" in slug:
            raise ValueError("Client: module tidak valid")
        result = self._request("GET", f"/{urllib.parse.quote(slug, safe='')}/offers", query=params, if_none_match=if_none_match)
        return cast(Optional[JsonDict], result)

    def list_pulsa_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("pulsa", params=params, if_none_match=if_none_match)

    def list_data_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("data", params=params, if_none_match=if_none_match)

    def list_voice_sms_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("voice-sms", params=params, if_none_match=if_none_match)

    def list_game_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("games", params=params, if_none_match=if_none_match)

    def list_gift_voucher_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("gift-vouchers", params=params, if_none_match=if_none_match)

    def list_tv_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("tv", params=params, if_none_match=if_none_match)

    def list_bill_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("bills", params=params, if_none_match=if_none_match)

    def list_check_offers(self, params: Optional[JsonDict] = None, if_none_match: Optional[str] = None) -> Optional[JsonDict]:
        return self.list_category_offers("checks", params=params, if_none_match=if_none_match)

    # ---- Cek tagihan ----

    def create_quote(self, input_: JsonDict, idempotency_key: str) -> JsonDict:
        """Cek tagihan pascabayar; harga dikunci sampai expires_at. Wajib idempotency_key."""
        return self._json("POST", "/quotes", body=input_, idempotency_key=idempotency_key)

    def get_quote(self, id_: str) -> JsonDict:
        return self._json("GET", f"/quotes/{urllib.parse.quote(id_, safe='')}")

    def create_validation(self, input_: JsonDict) -> JsonDict:
        """Cek nama pelanggan (mis. PLN) sebelum membeli. Tidak mengunci harga, tanpa Idempotency-Key."""
        return self._json("POST", "/validations", body=input_)

    # ---- Pesanan ("Mulai di sini") ----

    def create_order(self, input_: JsonDict) -> JsonDict:
        """Aman diulang dengan `reference` dan isi yang sama: jawabannya pesanan semula dengan "replayed": True.

        Bila jawaban tidak sampai (NetworkError, UnexpectedResponseError, HTTP 5xx), ulangi persis seperti itu.
        """
        return self._json("POST", "/orders", body=input_)

    def find_orders_by_reference(self, reference: str) -> JsonDict:
        """0 atau 1 pesanan di "data". Kosong = reference itu belum menghasilkan pesanan."""
        return self._json("GET", "/orders", query={"reference": reference})

    def get_order(self, id_: str) -> JsonDict:
        return self._json("GET", f"/orders/{urllib.parse.quote(id_, safe='')}")

    def confirm_order(self, id_: str) -> JsonDict:
        return self._json("POST", f"/orders/{urllib.parse.quote(id_, safe='')}/confirm")

    # ---- Cek identitas (nickname game, akun e-wallet, pelanggan PLN) ----

    def create_check(self, input_: JsonDict, idempotency_key: Optional[str] = None) -> JsonDict:
        """Isi input_["reference"] atau idempotency_key (salah satu wajib)."""
        return self._json("POST", "/checks", body=input_, idempotency_key=idempotency_key)

    def get_check(self, id_: str) -> JsonDict:
        return self._json("GET", f"/checks/{urllib.parse.quote(id_, safe='')}")

    # ---- Transaksi (kontrol penuh) ----

    def create_transaction(self, input_: JsonDict, idempotency_key: str) -> JsonDict:
        """Isi salah satu dari {product_code,customer_inputs} atau {quote_id}. Kebanyakan integrasi cukup pakai create_order(). Wajib idempotency_key."""
        return self._json("POST", "/transactions", body=input_, idempotency_key=idempotency_key)

    def list_transactions(self, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", "/transactions", query=params)

    def get_transaction(self, id_: str) -> JsonDict:
        return self._json("GET", f"/transactions/{urllib.parse.quote(id_, safe='')}")

    # ---- Komplain (wajib diintegrasikan) ----

    def create_complaint(self, input_: JsonDict) -> JsonDict:
        """{"transaction_ids": [...], "reason": "not_received", "note": ""}. Ajukan pada hari yang sama."""
        return self._json("POST", "/complaints", body=input_)

    def list_complaints(self, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", "/complaints", query=params)

    def confirm_complaint_delivered(self, id_: str) -> JsonDict:
        return self._json("POST", f"/complaints/{urllib.parse.quote(id_, safe='')}/confirm-delivered")

    # ---- Saldo ----

    def get_balance(self) -> JsonDict:
        return self._json("GET", "/balance")

    def list_balance_movements(self, params: Optional[JsonDict] = None) -> Any:
        """params: from, to, type, order, limit, cursor. format="csv" mengembalikan string CSV mentah."""
        return self._request("GET", "/balance/movements", query=params)

    # ---- Laporan (format="csv" mengembalikan string CSV mentah) ----

    def report_transactions(self, params: Optional[JsonDict] = None) -> Union[JsonDict, str]:
        return cast(Union[JsonDict, str], self._request("GET", "/reports/transactions", query=params))

    def report_topups(self, params: Optional[JsonDict] = None) -> Union[JsonDict, str]:
        return cast(Union[JsonDict, str], self._request("GET", "/reports/topups", query=params))

    def report_daily_summary(self, params: Optional[JsonDict] = None) -> Union[JsonDict, str]:
        return cast(Union[JsonDict, str], self._request("GET", "/reports/summary", query=params))

    # ---- Top-up ----

    def create_topup(self, input_: JsonDict, idempotency_key: str) -> JsonDict:
        return self._json("POST", "/topups", body=input_, idempotency_key=idempotency_key)

    def list_topups(self, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", "/topups", query=params)

    def get_topup(self, id_: str) -> JsonDict:
        return self._json("GET", f"/topups/{urllib.parse.quote(id_, safe='')}")

    def cancel_topup(self, id_: str) -> JsonDict:
        """Membatalkan tagihan yang masih pending. Jangan dipakai bila sudah mentransfer."""
        return self._json("POST", f"/topups/{urllib.parse.quote(id_, safe='')}/cancel")

    def report_topup_payment(self, id_: str) -> JsonDict:
        return self._json("POST", f"/topups/{urllib.parse.quote(id_, safe='')}/payment-report")

    # ---- Webhook ----

    def list_webhook_endpoints(self) -> JsonDict:
        return self._json("GET", "/webhook-endpoints")

    def create_webhook_endpoint(self, input_: JsonDict, idempotency_key: str) -> JsonDict:
        """Secret hanya tampil pada respons pertama (201) -- simpan segera, tak bisa dilihat ulang. Wajib idempotency_key."""
        return self._json("POST", "/webhook-endpoints", body=input_, idempotency_key=idempotency_key)

    def get_webhook_endpoint(self, id_: str) -> JsonDict:
        return self._json("GET", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}")

    def update_webhook_endpoint(self, id_: str, input_: JsonDict) -> JsonDict:
        return self._json("PATCH", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}", body=input_)

    def delete_webhook_endpoint(self, id_: str) -> None:
        self._request("DELETE", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}")

    def rotate_webhook_secret(self, id_: str, idempotency_key: str) -> JsonDict:
        """Secret baru hanya tampil sekali; secret lama tetap berlaku 24 jam. Wajib idempotency_key."""
        return self._json("POST", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}/rotate-secret", idempotency_key=idempotency_key)

    def send_webhook_test_event(self, id_: str, idempotency_key: str) -> JsonDict:
        return self._json("POST", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}/test", idempotency_key=idempotency_key)

    def resend_failed_webhooks(self, id_: str, since: Optional[str] = None) -> JsonDict:
        """Kirim ulang semua kiriman yang gagal permanen (baku 7 hari terakhir). Ulangi selama has_more True."""
        body = {"since": since} if since else {}
        return self._json("POST", f"/webhook-endpoints/{urllib.parse.quote(id_, safe='')}/resend-failed", body=body)

    def list_webhook_deliveries(self, params: Optional[JsonDict] = None) -> JsonDict:
        return self._json("GET", "/webhook-deliveries", query=params)

    def list_webhook_delivery_attempts(self, id_: str) -> JsonDict:
        return self._json("GET", f"/webhook-deliveries/{urllib.parse.quote(id_, safe='')}/attempts")

    def resend_webhook_delivery(self, id_: str) -> JsonDict:
        return self._json("POST", f"/webhook-deliveries/{urllib.parse.quote(id_, safe='')}/resend")
