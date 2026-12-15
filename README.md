# Ticket Reliability Lab

API pemesanan tiket untuk eksperimen DevSecOps/SRE lokal. Implementasi mencakup Acara/Pesanan yang atomik dan idempoten, observability/baseline lokal, CI keamanan, deployment dan rollback API beridentitas digest, eksperimen gangguan PostgreSQL, serta eksperimen rilis rusak terkontrol dengan deteksi alert dan rollback. Semua eksperimen berjalan lokal dan terisolasi, bukan klaim uptime produksi.

Panduan reviewer dan indeks bukti: [docs/portfolio.md](docs/portfolio.md). Bukti JSON dan catatan eksekusi ada di [reports/README.md](reports/README.md), run CI di [reports/ci-evidence.md](reports/ci-evidence.md), postmortem insiden rilis rusak di [docs/postmortem-broken-release.md](docs/postmortem-broken-release.md), rekaman demo di [docs/demo.md](docs/demo.md), dan hasil verifikasi panduan akhir di [reports/verification.md](reports/verification.md).

## Prasyarat

- Docker Desktop dengan Linux containers dan Docker Compose v2; daemon harus berjalan.
- Port lokal 8000, 3000, 9090, dan 9093 tersedia. Semua port host hanya dipublikasikan ke `127.0.0.1`; PostgreSQL tidak membuka port host.
- Untuk tooling Python di host: Python 3.13 dan uv yang sudah mendapat patch keamanan (minimal 0.13.4). Dependency dikunci dalam `uv.lock`; builder/test Docker memakai uv 0.13.15, sedangkan runtime tidak membawa uv atau pip.

Mode development lokal tidak memerlukan cloud atau kredensial eksternal. Build pertama memerlukan internet untuk image dan dependency. Kredensial PostgreSQL dalam Compose hanya untuk lab lokal, bukan deployment produksi. CI dan penerbitan rilis memakai GitHub Actions serta GHCR.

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

## Observability lokal

`docker compose up --build --wait` juga menjalankan:

- Grafana: `http://127.0.0.1:3000/d/ticket-lab/` dengan dashboard terprovisi dan akses lokal anonim sebagai Viewer.
- Prometheus: `http://127.0.0.1:9090/`, scrape setiap satu detik.
- Alertmanager: `http://127.0.0.1:9093/`, penerimaan alert melalui UI/API lokal. Tidak ada pengiriman email atau Slack.
- Metrics aplikasi: `http://127.0.0.1:8000/metrics`.
- Log JSON: `docker compose logs --no-log-prefix api`.

Dashboard memakai komponen Grafana bawaan: keberhasilan respons server, latency sukses p50/p95/p99, error database, traffic per outcome, dan alert aktif. Gunakan time picker dan refresh Grafana; data kosong berarti belum ada observasi atau scrape bermasalah, bukan layanan sehat.

Rasio dashboard adalah keberhasilan respons server, dengan 3xx/5xx sebagai kegagalan dan penolakan bisnis/input tidak sah dipisahkan. **Timeout atau koneksi gagal pada klien hanya terhitung lengkap dalam laporan beban**, bukan rasio respons server. Histogram dashboard memperkirakan quantile dari bucket; laporan beban memakai percentile nearest-rank dari latency klien yang sukses.

Label metrics hanya method terbatas, template route, dan outcome tetap. Path UUID mentah, query, header, body, identitas Pesanan, dan kunci idempotensi tidak menjadi label atau log request. Error database tercatat sebagai event tersanitasi tanpa pesan exception. Log sistem Uvicorn hanya menyimpan metadata, bukan traceback yang mungkin sensitif. In-process metrics membutuhkan satu worker, sesuai Compose; jangan menambah worker tanpa strategi agregasi.

Prometheus menyimpan riwayat lokal dua jam selama container hidup. Dashboard diprovisi ulang dari konfigurasi; `down` tidak mempertahankan riwayat metrics atau perubahan UI Grafana. Volume PostgreSQL tetap dipertahankan.

Versi monitoring dipatok dari rilis upstream: [Prometheus 3.17.0](https://github.com/prometheus/prometheus/releases/tag/v3.17.0), [Alertmanager 0.35.1](https://github.com/prometheus/alertmanager/releases/tag/v0.35.1), dan [Grafana 13.4.0](https://github.com/grafana/grafana/releases/tag/v13.4.0). Ini bukan klaim bahwa image sudah diaudit keamanan.

## Baseline dan target eksperimen

Tooling beban berjalan dari host dengan dependency development:

```sh
uv sync --frozen
```

Siapkan Acara khusus berkapasitas besar; jangan menggunakan Acara demo kecil atau mereset penjualan agar hasil terlihat sehat. Contoh Acara lab yang terpisah:

```sh
docker compose exec -T postgres psql -U ticket_lab -d ticket_lab -v ON_ERROR_STOP=1 -c "INSERT INTO acara (id, nama, kapasitas_tiket) VALUES (900003, 'Baseline Lokal', 100000) ON CONFLICT (id) DO NOTHING"
```

Pastikan sisa kapasitas masih cukup sebelum pengukuran ulang. Buat direktori output jika belum ada, lalu jalankan beban singkat:

```sh
uv run --frozen python scripts/baseline.py --url http://127.0.0.1:8000 --acara-id 900003 --duration 5 --concurrency 4 --timeout 3 --output reports/baseline.json --metadata reports/environment.json
```

`reports/environment.json` menyimpan hanya informasi mesin, resource Docker, identitas image, jumlah data awal, dan kondisi pengujian yang tidak sensitif. Sesuaikan metadata saat lingkungan berubah. File output diganti saat menjalankan ulang; simpan hasil sebelumnya dengan nama lain jika masih diperlukan sebagai bukti.

Setiap worker memakai koneksi HTTP persisten, bergantian `GET /acara` dan `POST /pesanan`, dengan kunci baru untuk tiap pemesanan dan tanpa retry otomatis. Durasi aktual mencakup request yang masih berjalan setelah batas penjadwalan. Maksimum 100.000 percobaan; semua hasil tetap masuk laporan.

Rasio keberhasilan klien memakai seluruh percobaan valid sebagai denominator, termasuk timeout, koneksi gagal, error server, penolakan bisnis, dan respons tak sesuai kontrak. Penolakan bisnis dilaporkan terpisah dan membuat baseline tidak layak. `baseline_eligible` juga membutuhkan kedua operasi berhasil, seluruh percobaan sukses, dan batas percobaan tidak terlampaui. Gagal baseline bukan alasan menyembunyikan hasil atau mengubah target setelah insiden.

`reports/baseline.json` adalah hasil pengukuran, `reports/targets.json` membekukan target dan kriteria sehat beserta hash baseline sebelum fault injection, dan `reports/alert-proof.json` mencatat bukti alert serta pemulihan. Nilainya hanya berlaku untuk mesin, traffic, dan jendela lokal yang dicatat; bukan uptime produksi/bulanan.

Untuk mengulang proof singkat: pastikan baseline/target sudah tersimpan dan aturan Prometheus sudah dimuat, jalankan traffic valid, catat waktu UTC, hentikan PostgreSQL, lalu amati alert firing di API Prometheus dan Alertmanager. Selalu hidupkan PostgreSQL kembali, periksa `/readyz`, jalankan traffic sehat sesuai target, dan tunggu alert resolved. Catat waktu mulai gangguan, firing pertama yang teramati, penerimaan Alertmanager, dan konfirmasi sehat; jangan menyamakan waktu awal pending dengan waktu firing. Rincian perintah, kriteria, dan hasil yang benar-benar diamati terdapat dalam `reports/README.md`.

## CI keamanan dan image rilis

Kode publik: [v0rein/ticket-reliability-lab](https://github.com/v0rein/ticket-reliability-lab). [Workflow CI](https://github.com/v0rein/ticket-reliability-lab/actions/workflows/ci.yml) memisahkan quality, pemindaian keamanan, dan penerbitan image. PR tidak mendapat izin publikasi; hanya main tanpa fixture yang dapat menerbitkan setelah seluruh gerbang lulus.

Lihat [panduan CI keamanan](docs/security-ci.md) untuk kebijakan secret/dependency, dua eksperimen penolakan yang terisolasi, versi scanner/database dalam job summary, serta cara mengambil dan memverifikasi image berdasarkan digest. Penerbitan ke registry tidak melakukan deployment otomatis ke mesin lokal.

## Deploy dan rollback API

[Runbook deployment](docs/deployment.md) memakai stack rilis terpisah dari development, image CI berdasarkan digest, dan catatan versi sebelum/sesudah. Satu perintah mengganti hanya API; rollback eksplisit memilih digest baik sebelumnya. PostgreSQL dan volume datanya tidak dihapus atau dibuat ulang oleh perintah deployment.

Ikuti prasyarat dan bootstrap runbook sebelum menjalankan:

```sh
uv run --frozen python scripts/deploy.py "$API_IMAGE"
```

Proof host dengan Docker nyata menjalankan pergantian image, pembacaan/retry Pesanan, pemeriksaan skema/volume, dan kasus kegagalan. Perintah lengkap serta batas kompatibilitas terdapat di runbook; rollback API bukan pemulihan database.

## Eksperimen database terputus

[Runbook gangguan PostgreSQL](docs/database-outage.md) menjalankan traffic, fault injection, alert, dan pemulihan pada proyek Compose unik. Target sehat dibekukan sebelum gangguan; bukti HTTP, metrics/log, timestamp alert, dan retry Pesanan disimpan dalam laporan.

```sh
uv run --frozen python scripts/prove_database_outage.py --output reports/database-outage.json
```

Eksperimen mempertahankan volume dan tidak menargetkan stack development. Hasil gagal tetap dilaporkan; ini bukan restore backup atau jaminan high availability.

## Eksperimen rilis rusak

[Runbook rilis rusak](docs/broken-release.md) membangun image eksperimen lokal dari image baik yang sama, memaksakan `POST /pesanan` menjadi `503` hanya pada image itu, lalu menjalankan traffic, alert, rollback eksplisit, dan pemeriksaan Pesanan. Image rusak diberi label `io.ticket-lab.experiment=broken-release`, tidak dipublish, dan tetap dipindai Trivy sebelum dipakai. `scripts/deploy.py` hanya menerima image ID lokal tersebut dengan `--experiment-image` pada proyek `ticket-lab-broken-proof-*`.

```sh
uv run --frozen python scripts/prove_broken_release.py \
  --broken-image "$BROKEN_ID" \
  --image-scan "$SCAN_DIR/broken-image-trivy.json" \
  --output reports/broken-release.json
```

Laporan mencatat dampak request, waktu deteksi alert, durasi rollback, waktu layanan sehat kembali, retry Pesanan tanpa duplikasi, dan identitas volume database yang dipertahankan. Rekaman eksekusi nyata dan cara memutarnya ada di [docs/demo.md](docs/demo.md) (`docs/demo/broken-release.cast`); analisis dampak, timeline, penyebab, pemulihan, dan pencegahan ada di [postmortem](docs/postmortem-broken-release.md). Ringkasan angka aktual dan indeks seluruh bukti ada di [docs/portfolio.md](docs/portfolio.md) dan [reports/README.md](reports/README.md).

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
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_telemetry.py
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_baseline.py
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_broken_release.py
docker compose -f compose.test.yaml run --rm tests uv run --frozen pytest -q tests/test_docs_links.py
```

## Pemeriksaan statis

```sh
uv sync --frozen
uv run --frozen mypy
uv run --frozen ruff check src scripts tests
uv run --frozen python scripts/check_docs.py
```

Tidak ada target coverage numerik. Fokus test: perilaku HTTP yang terlihat pengguna dengan PostgreSQL nyata. Terminologi domain terdapat dalam `GLOSSARY.md`; issue tetap memakai Markdown lokal.
