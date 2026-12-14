# Ticket Reliability Lab

API pemesanan tiket untuk eksperimen DevSecOps/SRE lokal. Implementasi saat ini mencakup daftar Acara, pembuatan/pembacaan Pesanan yang atomik dan idempoten, serta pemeriksaan kesiapan. Observability dan eksperimen reliability berikutnya belum tersedia.

## Prasyarat

- Docker Desktop dengan Linux containers dan Docker Compose v2; daemon harus berjalan.
- Port lokal 8000 tersedia. API hanya dipublikasikan ke `127.0.0.1`; PostgreSQL tidak membuka port host.
- Untuk tooling Python di host: Python 3.13 dan uv. Dependency dikunci dalam `uv.lock`; Docker menggunakan uv 0.9.8.

Tidak memerlukan cloud atau kredensial eksternal. Build pertama memerlukan internet untuk image dan dependency. Kredensial PostgreSQL dalam Compose hanya untuk lab lokal, bukan deployment produksi.

## Jalankan dan periksa

```sh
docker compose up --build --wait
curl --fail http://127.0.0.1:8000/readyz
curl --fail http://127.0.0.1:8000/acara
```

Di Windows PowerShell, gunakan `curl.exe` jika `curl` merupakan alias PowerShell.

`GET /readyz` mengembalikan `200 {"status":"ready"}` hanya jika database serta kolom Acara dan Pesanan yang dibutuhkan dapat diakses. Gangguan database atau skema belum tersedia menghasilkan `503 {"status":"not_ready"}`. Koneksi dan statement database dibatasi masing-masing dua detik; bukan jaminan batas waktu seluruh request.

`GET /acara` mengembalikan daftar terurut berdasarkan ID:

```json
[{"id":1,"nama":"DevSecOps Local","kapasitas_tiket":100}]
```

Database tanpa Acara menghasilkan `200 []`. Ketika database tidak tersedia, endpoint mengembalikan `503`, bukan daftar kosong palsu atau detail koneksi.

## Membuat dan membaca Pesanan

```sh
curl --fail -X POST http://127.0.0.1:8000/pesanan -H "Content-Type: application/json" -H "Idempotency-Key: demo-001" -d '{"acara_id":1}'
```

Input hanya memiliki `acara_id`: integer positif sampai `9223372036854775807`; field tambahan ditolak. Header `Idempotency-Key` wajib, case-sensitive, sepanjang 1–128 karakter dari `A-Z`, `a-z`, `0-9`, `.`, `_`, `:`, atau `-`. Gunakan kunci baru untuk pemesanan baru, bukan untuk setiap percobaan mengirim ulang.

Respons memuat `id` berupa UUID dan `acara_id`. Pembuatan pertama menghasilkan `201`; request ulang dengan kunci dan isi sama menghasilkan `200` dengan Pesanan yang sama, termasuk setelah kapasitas habis atau API restart. Kunci berlaku global di lab ini, tanpa login atau kedaluwarsa otomatis.

Untuk membaca Pesanan, ganti UUID pada URL berikut dengan `id` dari respons:

```sh
curl --fail http://127.0.0.1:8000/pesanan/UUID_DARI_RESPONS
```

| Kondisi | Status | Respons |
| --- | --- | --- |
| Kunci sama, `acara_id` berbeda | 409 | `{"detail":"kunci_idempotensi_berbeda"}` |
| Kapasitas habis | 409 | `{"detail":"kapasitas_habis"}` |
| Acara tidak ada | 404 | `{"detail":"acara_tidak_ditemukan"}` |
| Pesanan tidak ada | 404 | `{"detail":"pesanan_tidak_ditemukan"}` |
| Input/header/UUID tidak sah | 422 | Detail validasi |
| Database tidak tersedia atau transaksi gagal | 503 | `{"status":"not_ready"}` |

Kapasitas Tiket tetap; jumlah terjual bertambah dalam transaksi yang sama dengan penyimpanan Pesanan dan kunci idempotensi. Request serentak tidak boleh menjual melebihi kapasitas. Kegagalan tidak mengikat kunci atau mengurangi kapasitas jika transaksi tidak commit.

Timeout, koneksi terputus, atau `503` tidak selalu membuktikan transaksi belum commit. Jika hasil belum diketahui, retry dengan **kunci dan isi yang sama**; jangan membuat kunci baru. Konfirmasi hanya dikirim setelah commit berhasil. Saat retry, Pesanan yang sudah commit dikembalikan tanpa membeli tiket lagi.

## Inisialisasi dan data contoh

Bootstrap otomatis menyiapkan tabel dan data contoh sebelum API dijalankan. Kedua perintah dapat diulang:

```sh
docker compose run --rm bootstrap python -m ticket_lab.db init
docker compose run --rm bootstrap python -m ticket_lab.db seed
```

Seed memakai ID Acara tetap dan tidak menggandakan atau menimpa Acara yang sudah ada, termasuk jumlah tiket terjual. `init` menambahkan penghitung tiket terjual dan tabel Pesanan ke database versi awal tanpa menghapus Acara. Ini bukan framework migrasi skema umum; perubahan skema berikutnya tetap memerlukan strategi kompatibilitas tersendiri.

## Restart, gangguan, dan penghentian

```sh
docker compose restart api postgres
```

API mungkin mengembalikan `503` selama PostgreSQL mulai kembali. Periksa `/readyz` sampai siap, lalu `/acara`; data berada dalam named volume PostgreSQL dan tetap ada setelah restart.

Untuk mencoba gangguan database secara terkontrol:

```sh
docker compose stop postgres
curl -i http://127.0.0.1:8000/readyz
curl -i http://127.0.0.1:8000/acara
docker compose start postgres
```

Kedua request saat database berhenti harus menghasilkan `503`. Setelah database siap kembali, request kembali berhasil tanpa restart API.

```sh
docker compose down
```

Perintah tersebut menghentikan dan menghapus container/network proyek, tetapi mempertahankan named volume. Menjalankan setup lagi memakai data yang sama. **Jangan menambahkan `--volumes` atau `-v` kecuali memang ingin menghapus seluruh data lab.**

## Test HTTP dengan PostgreSQL terisolasi

```sh
docker compose -f compose.test.yaml build tests
docker compose -f compose.test.yaml run --rm tests
docker compose -f compose.test.yaml down
```

Stack test memakai proyek Compose terpisah, tanpa port database host dan tanpa volume persisten. Setiap test membuat database acak lalu menghapus hanya database tersebut. Jangan arahkan `TEST_DATABASE_URL` ke database pengguna; role test memerlukan izin membuat dan menghapus database.

Test memverifikasi HTTP dengan PostgreSQL nyata: daftar/seed, upgrade skema awal, kesiapan, validasi Pesanan, kapasitas tepat habis, idempotensi, request serentak, dan pemulihan database. Gangguan commit disuntikkan lewat constraint PostgreSQL yang ditunda sampai commit. Test proses HTTP membuktikan replay setelah restart API dan setelah proxy benar-benar membuang respons yang sudah diterima dari upstream. Tidak ada endpoint produksi khusus fault injection atau mock PostgreSQL. Persistensi lintas container juga diperiksa melalui langkah operasional di atas.

Menjalankan satu file test:

```sh
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_acara.py
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_readiness.py
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_pesanan.py
```

## Pemeriksaan statis

```sh
uv sync --frozen
uv run --frozen mypy
uv run --frozen ruff check src tests
```

Tidak ada target coverage numerik. Fokus test: perilaku HTTP yang terlihat pengguna dengan PostgreSQL nyata. Terminologi domain terdapat dalam `GLOSSARY.md`; issue tetap memakai Markdown lokal.
