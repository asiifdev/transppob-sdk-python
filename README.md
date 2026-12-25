<p align="center">
  <img src="https://transppob.asia/brand/transppob-wordmark.svg" alt="TransPPOB" height="40">
</p>

<p align="center">
  <a href="https://transppob.asia">Website</a> ·
  <a href="https://docs.transppob.asia">Dokumentasi API</a> ·
  <a href="https://pypi.org/project/transppob/">PyPI</a>
</p>

# transppob (Python)

**TransPPOB** adalah platform API PPOB (Payment Point Online Bank) multi-tenant: satu API yang konsisten, aman
standar perbankan, dan terdokumentasi untuk pulsa, paket data, listrik PLN, e-wallet, voucher game, dan
tagihan lainnya — dipakai merchant untuk membangun produk top-up/pembayaran mereka sendiri di atasnya.
Dokumentasi API lengkap di https://docs.transppob.asia (spesifikasi mentah: https://api.transppob.asia/openapi.yaml)
— itulah sumber kebenaran; SDK ini diturunkan darinya. Pendaftaran Sandbox instan & pengajuan KYC Produksi tersedia mandiri melalui https://app.transppob.asia/daftar/.

Ini adalah SDK Python resmi untuk API tersebut. Mencakup seluruh permukaan kontrak publik: katalog, cek
tagihan (quotes/validations), pesanan (`/orders`, cara yang disarankan untuk mulai), transaksi lanjutan,
saldo, laporan, top-up, dan manajemen webhook endpoint + verifikasi tanda tangan. Tanpa dependensi runtime
(`urllib` bawaan + `hmac`/`hashlib`). Butuh Python 3.9+.

## Pasang

```
pip install transppob
```

## Pakai

> **Catatan bentuk respons:** setiap method mengembalikan `dict` Python hasil `json.loads(body)` — persis
> badan JSON yang dibalas API (lihat kontrak di https://docs.transppob.asia), dengan isi sebenarnya ada di
> kunci `["data"]`-nya — jadi selalu ambil lewat `["data"]`. Perkecualian:
> `get_catalog_root`/`get_catalog_tree` (304 -> `None`), `delete_webhook_endpoint` (204 -> `None`), dan
> `report_*` (bisa berupa `str` CSV mentah, lihat §5).

### 1. Inisialisasi client

```python
import os
from transppob import Client

client = Client(os.environ["TRANSPPOB_API_KEY"])
# opsional: Client(api_key, base_url=..., transport=..., timeout_seconds=...)
```

`api_key` wajib diisi (lempar `ValueError` kalau kosong). Jangan commit API key ke git.

### 2. Lihat katalog produk

```python
tree = client.get_catalog_tree()  # {"data": [...pohon 5 level...], "meta": {...}}
hasil = client.search_products("telkomsel pulsa")  # {"data": [...Product...], "meta": {...}}
produk = client.get_product("TSEL5")["data"]
```

`get_catalog_root`/`get_catalog_tree` dan `list_*_offers` mendukung cache HTTP: simpan `tree["etag"]`, lalu kirim
sebagai `if_none_match`. Bila katalog belum berubah, hasilnya `None` (bukan error). Alternatif lebih sederhana untuk mendeteksi perubahan: `list_catalog_changes(sejak_versi)`
dengan `sejak_versi` dari `meta["catalog_version"]` pada respons `get_catalog_tree`.

### 3. Buat transaksi -- cara termudah: `create_order()`

Ini jalur yang disarankan untuk kebanyakan kasus (satu panggilan, markup & harga sudah final di respons):

```python
from transppob import ApiError, NetworkError, UnexpectedResponseError

pesanan = {
    "reference": "INV-1001",  # ID pesanan milik Anda, satu untuk satu pembelian
    "product_code": "TSEL5",
    "customer_inputs": {"customer_no": "081234567890"},
    "max_price": 6000,  # opsional: tolak bila harga sudah di atas ini
}
try:
    order = client.create_order(pesanan)["data"]
    # order["status"]: "pending" | "need_action" | "success" | "failed"

    # Cek status kapan saja (misalnya sesudah "pending"):
    terbaru = client.get_order(order["id"])["data"]

    # Pascabayar berhenti di need_action: tampilkan tagihannya, lalu bayar sesudah pengguna setuju.
    if terbaru["status"] == "need_action":
        print(terbaru["action"]["customer_name"], terbaru["action"]["amount"])
        client.confirm_order(order["id"])
except ApiError as e:
    if e.status >= 500:
        pass  # hasil belum diketahui: kirim lagi `pesanan` yang sama persis
    elif e.code == "rate_limited":
        pass  # tunggu e.retry_after_seconds detik, lalu ulangi
    else:
        # Ditolak, belum ada pembelian. Cabangkan pada e.code, bukan str(e).
        print(e.status, e.code, e.details, e.request_id)
except (NetworkError, UnexpectedResponseError):
    # HASIL BELUM DIKETAHUI: pesanan bisa saja sudah masuk. Jangan membuat reference baru.
    # Kirim lagi `pesanan` yang sama persis sampai dijawab.
    pass
```

- **Mengulang aman.** `reference` dan isi yang sama mengembalikan pesanan semula dengan `"replayed": True`, tanpa pembelian baru.
- **Permintaan yang ditolak tidak menghabiskan `reference`.** Betulkan kode, nomor, atau `max_price`, lalu kirim lagi dengan `reference` yang sama.
- **`reference_reuse`** berarti reference itu sudah punya pesanan dengan isi berbeda. Periksa dengan `client.find_orders_by_reference("INV-1001")` sebelum membeli lagi.
- **`success` bisa berubah menjadi `failed`** bila dananya dikembalikan kemudian; `refunded_at` terisi. Dengarkan webhook `transaction.reversed`.

### 4. Jalur lanjutan: cek tagihan, cek nama, transaksi

`idempotency_key` wajib untuk `create_quote` dan `create_transaction`: buat satu per pembelian, simpan, dan pakai lagi
saat mengulang.

```python
nama = client.create_validation({"product_code": "PLN20", "customer_inputs": {"customer_no": "12345678901"}})["data"]
if nama["valid"]:
    print(nama["customer_name"])  # tampilkan sebelum pelanggan membayar

quote = client.create_quote(
    {"product_code": "PLN-PASCABAYAR", "customer_inputs": {"customer_no": "530000000001"}},
    "INV-1002-cek",
)["data"]
# tampilkan quote["total_price"]; berlaku sampai quote["expires_at"]
trx = client.create_transaction({"quote_id": quote["quote_id"]}, "INV-1002-bayar")["data"]

akun = client.create_check({"product_code": "CDANA", "customer_inputs": {"customer_no": "081234567890"}, "reference": "CEK-1"})["data"]
```

### 5. Saldo & laporan

```python
balance = client.get_balance()["data"]  # {"available": {"amount", "currency"}, "held": ..., "total": ...}
movements = client.list_balance_movements({"from": "2026-12-01", "to": "2026-12-14", "type": "refund"})["data"]

# Laporan transaksi, bisa dict JSON atau string CSV mentah tergantung format:
hasil_json = client.report_transactions({"from": "2026-12-01", "to": "2026-12-14"})
csv = client.report_transactions({"from": "2026-12-01", "to": "2026-12-14", "format": "csv"})
if isinstance(csv, str):
    with open("laporan.csv", "w") as f:
        f.write(csv)  # format="csv" selalu string mentah, bukan dict
```

### 6. Top-up saldo

```python
topup = client.create_topup(
    {"amount": 1_000_000, "method": "bank_transfer", "bank": "bca"},
    "TOPUP-2026-12-14-01",  # idempotency_key: simpan, pakai lagi saat mengulang
)["data"]
# Belum ditransfer dan ingin batal: client.cancel_topup(topup["id"])
```

### 7. Webhook: terima & verifikasi event

Anda akan menerima event (status transaksi berubah, katalog berubah, dll.) via webhook yang sudah Anda
daftarkan lewat `create_webhook_endpoint(...)`. **Body request HARUS mentah (sebelum di-parse)** saat
diverifikasi -- signature dihitung dari bytes mentah, bukan dari dict yang sudah di-parse ulang.

```python
from transppob import verify_webhook_signature
import json

# Contoh Flask -- request.get_data() mengembalikan bytes mentah, JANGAN request.get_json() dulu:
raw_body = request.get_data()
ok = verify_webhook_signature(request.headers.get("X-PPOB-Signature", ""), raw_body, webhook_secret)
if not ok:
    abort(401)  # signature salah, atau timestamp kedaluwarsa (>5 menit baku; argumen ke-4 mengubahnya)

event = json.loads(raw_body)
# transaction.*: event["data"] adalah transaksinya (event["data"]["id"], ["status"], ["reference"]).
# Simpan id event Anda sendiri sebelum memprosesnya, lalu skip kalau sudah pernah diproses --
# webhook bisa dikirim lebih dari sekali (at-least-once delivery), proses harus idempoten.
# balas cepat (200); proses berat lakukan async setelah respons
```

Mendaftar/kelola endpoint webhook lewat API (bukan dashboard):

```python
endpoint = client.create_webhook_endpoint(
    {"url": "https://toko-saya.com/webhook/transppob", "event_types": ["transaction.success", "transaction.failed", "transaction.reversed"]},
    "webhook-toko-saya",  # idempotency_key
)["data"]
if "secret" in endpoint:
    # simpan SEKARANG -- dipakai sebagai argumen ke-3 verify_webhook_signature, hanya tampil sekali (saat create)
    simpan_secret_anda(endpoint["secret"])

# Sesudah server Anda sempat mati, kirim ulang semua yang gagal:
client.resend_failed_webhooks(endpoint["id"])

# Rotasi secret berkala (secret lama tetap berlaku 24 jam agar tak ada downtime verifikasi):
rotasi = client.rotate_webhook_secret(endpoint["id"], "rotasi-2026-12")["data"]
```

## Kembangkan

```
python3 -m venv .venv && .venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

## Komplain (wajib diintegrasikan)

```python
client.create_complaint({"transaction_ids": ["txn_..."], "reason": "not_received"})
client.list_complaints({"status": "open"})
```

Ajukan pada hari yang sama dan dengarkan webhook `complaint.updated`.
