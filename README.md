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
produk = client.get_product("telkomsel-pulsa-5000")["data"]
```

`get_catalog_root`/`get_catalog_tree` mendukung caching HTTP lewat argumen `if_none_match` (ETag dari
panggilan sebelumnya) -- kalau katalog belum berubah, server balas 304 dan method mengembalikan `None`
(bukan error). Alternatif lebih sederhana untuk mendeteksi perubahan: `list_catalog_changes(sejak_versi)`
dengan `sejak_versi` dari `meta["catalog_version"]` pada respons `get_catalog_tree`.

### 3. Buat transaksi -- cara termudah: `create_order()`

Ini jalur yang disarankan untuk kebanyakan kasus (satu panggilan, markup & harga sudah final di respons):

```python
from transppob import ApiError, UnexpectedResponseError

try:
    order = client.create_order({
        "reference": "order-saya-001",  # ID milik Anda sendiri, unik per percobaan transaksi baru
        "product_code": "telkomsel-pulsa-5000",
        "customer_inputs": {"customer_no": "081234567890"},
    })["data"]
    # order["status"]: "pending" | "need_action" | "success" | "failed"

    # Reference yang SAMA + payload yang SAMA -> aman dipanggil ulang (retry aman, tidak beli ganda).
    # Reference yang SAMA + payload BEDA -> server menolak (bukan membuat transaksi baru diam-diam).

    # Cek status kapan saja (mis. polling setelah status "pending"):
    terbaru = client.get_order(order["id"])["data"]

    # Sebagian produk pascabayar butuh konfirmasi eksplisit setelah tagihan tampil ke user:
    if terbaru["status"] == "need_action" and terbaru.get("action", {}).get("type") == "confirm_payment":
        # tampilkan terbaru["action"]["customer_name"] dan terbaru["action"]["amount"] ke user dulu...
        client.confirm_order(order["id"])  # ...baru konfirmasi setelah user setuju
except ApiError as e:
    # SELALU cabangkan pada e.code (stabil, mis. "insufficient_balance", "price_changed"),
    # JANGAN pada str(e) (teks untuk manusia, bisa berubah tanpa pemberitahuan).
    print(e.status, e.code, e.request_id)  # sertakan request_id saat lapor ke support
except UnexpectedResponseError:
    # Respons bukan JSON yang diharapkan -- anggap gagal/pending, cek ulang via get_order(...).
    pass
```

### 4. Jalur lanjutan: quote -> validasi -> transaksi

```python
import uuid

idem_key = str(uuid.uuid4())  # wajib untuk create_quote
quote = client.create_quote({
    "product_code": "telkomsel-pulsa-5000",
    "customer_inputs": {"customer_no": "081234567890"},
}, idem_key)["data"]
# tampilkan f"Rp{quote['total_price']['amount']}" ke user, berlaku sampai quote["expires_at"]...

validasi = client.create_validation({
    "product_code": "pln-pascabayar",
    "customer_inputs": {"customer_no": "1234567890"},
})["data"]
if validasi["valid"]:
    print(validasi["customer_name"])  # tampilkan nama pelanggan sebelum beli

trx = client.create_transaction({"quote_id": quote["quote_id"]})["data"]  # atau product_code + customer_inputs langsung
```

### 5. Saldo & laporan

```python
balance = client.get_balance()["data"]  # {"available": {"amount", "currency"}, "held": ..., "total": ...}
movements = client.list_balance_movements({"limit": 50})["data"]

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
    str(uuid.uuid4()),  # idempotency_key, wajib untuk create_topup
)["data"]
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
# Simpan id event Anda sendiri sebelum memprosesnya, lalu skip kalau sudah pernah diproses --
# webhook bisa dikirim lebih dari sekali (at-least-once delivery), proses harus idempoten.
# balas cepat (200); proses berat lakukan async setelah respons
```

Mendaftar/kelola endpoint webhook lewat API (bukan dashboard):

```python
endpoint = client.create_webhook_endpoint(
    {"url": "https://toko-saya.com/webhook/transppob", "event_types": ["transaction.updated"]},
    str(uuid.uuid4()),  # idempotency_key, wajib untuk create_webhook_endpoint
)["data"]
if "secret" in endpoint:
    # simpan SEKARANG -- dipakai sebagai argumen ke-3 verify_webhook_signature, hanya tampil sekali (saat create)
    simpan_secret_anda(endpoint["secret"])

# Rotasi secret berkala (secret lama tetap berlaku 24 jam agar tak ada downtime verifikasi):
rotasi = client.rotate_webhook_secret(endpoint["id"], str(uuid.uuid4()))["data"]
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
