# Bukti portofolio Ticket Reliability Lab

Panduan reviewer untuk menjalankan layanan, memeriksa bukti, dan mengulang demo insiden terkontrol. Semua angka berasal dari eksperimen lokal loopback yang tercatat di `reports/`; tidak ada klaim uptime produksi, SLO bulanan, atau high availability.

## Tujuan dan arsitektur

Ticket Reliability Lab adalah API pemesanan tiket untuk memperlihatkan reliability sebagai fokus dan keamanan sebagai gerbang rilis. Cakupannya: Acara/Pesanan atomik dan idempoten, readiness, metrics dan log JSON, dashboard/alert, baseline bertarget beku, CI GitHub Actions bergerbang, deployment/rollback berbasis digest, serta eksperimen gangguan database dan rilis rusak.

Aliran data:

1. `compose.yaml` menjalankan PostgreSQL, bootstrap satu kali, API FastAPI, Prometheus, Alertmanager, dan Grafana pada port loopback. Bootstrap menjalankan `init` lalu `seed` sebelum API dimulai.
2. Handler HTTP sinkron membuka koneksi PostgreSQL berbatas waktu. `GET /acara` membaca Acara terurut; `GET /readyz` memeriksa kolom yang dibutuhkan dan mengembalikan `503` tersanitasi bila database bermasalah.
3. `POST /pesanan` mengunci kunci idempotensi dengan advisory lock transaksi, mengembalikan Pesanan tersimpan bila kunci sudah ada, lalu melakukan update kapasitas terjaga dan insert Pesanan dalam transaksi yang sama. Respons sukses dikirim setelah commit. Retry dengan kunci dan isi sama tidak menambah penjualan; isi berbeda dengan kunci sama ditolak `409`.
4. Middleware ASGI menulis metrics berlabel terbatas dan log request JSON; metrics membedakan respons server, sedangkan timeout/koneksi gagal klien hanya lengkap di laporan beban.
5. GitHub Actions menjalankan quality, security, dan release. Hanya job release di `main` tanpa fixture yang mendapat `packages:write`; image dipindai sebelum push dan diterbitkan dengan digest GHCR tetap.
6. `scripts/deploy.py` mengganti hanya service API berdasarkan digest dan label source/revision, mencatat versi sebelum/sesudah, dan tidak menghidupkan ulang PostgreSQL atau menghapus volume. Proof host memakai proyek Compose terisolasi.

## Prasyarat dan versi tooling

- Docker Desktop dengan Linux containers, Docker Compose v2, dan daemon berjalan. Eksperimen memeriksa `docker context show`; gunakan engine lokal, bukan context server lain.
- Port loopback `8000`, `3000`, `9090`, `9093` tersedia untuk stack development. Proof dan eksperimen memilih port loopback bebas sendiri.
- Python 3.13 dan `uv` dengan patch keamanan (minimal 0.13.4) untuk tooling host; dependency dikunci di `uv.lock`. Builder/test Docker memakai `uv 0.13.15`, runtime tidak membawa `uv`/`pip`.
- Image yang dipatok: Python 3.13 Alpine, PostgreSQL 17, Prometheus `v3.17.0`, Alertmanager `v0.35.1`, Grafana `13.4.0`. Scanner CI dipatok di `.github/workflows/ci.yml`: Gitleaks `v8.30.1` dan Trivy `0.77.0` beserta digest container.
- Koneksi internet diperlukan saat image/dependency/scanner belum ada lokal dan untuk CI. Tidak ada cloud berbayar wajib. Repository publik memakai runner standar GitHub gratis dan GHCR; kebijakan penyedia dapat berubah dan package GHCR perlu publik agar pull anonim bekerja (lihat [panduan CI](security-ci.md#visibilitas-dan-biaya)).

## Setup, build, test, dan demo

Ikuti [README](../README.md) untuk seluruh perintah. Ringkasan jalur yang sudah diverifikasi:

```sh
docker compose up --build --wait
curl --fail http://127.0.0.1:8000/readyz
curl --fail http://127.0.0.1:8000/acara
```

```sh
uv sync --frozen
uv run --frozen mypy
uv run --frozen ruff check src scripts tests
docker compose -f compose.test.yaml build tests
docker compose -f compose.test.yaml run --rm tests
docker compose -f compose.test.yaml down
```

Demo operasional yang dapat diulang:

- Rilis rusak terkontrol, deteksi alert, rollback eksplisit, dan pemeriksaan Pesanan: [runbook rilis rusak](broken-release.md), rekaman [demo](demo.md), serta angka pada [laporan](../reports/broken-release.json) dan [postmortem](postmortem-broken-release.md).
- Gangguan PostgreSQL dan retry tanpa duplikasi: [runbook database terputus](database-outage.md).
- Deployment/rollback image CI: [runbook deployment](deployment.md).
- Gerbang CI dan dua fixture penolakan: [panduan CI](security-ci.md) serta [bukti run CI](../reports/ci-evidence.md).

## Indeks bukti

| Bukti | Isi yang dibuktikan | Cara memeriksa / mengulang |
| --- | --- | --- |
| [reports/ci-evidence.md](../reports/ci-evidence.md) | Run CI normal lulus; fixture secret palsu dan dependency rentan ditolak terpisah oleh scanner yang dimaksud; image rilis beridentitas digest/revisi | Tautan run GitHub Actions dan [docs/security-ci.md](security-ci.md); jalankan `gh workflow run ci.yml ...` sesuai runbook |
| [reports/environment.json](../reports/environment.json), [baseline.json](../reports/baseline.json), [targets.json](../reports/targets.json) | Spesifikasi mesin/image/data, parameter beban, latency/keberhasilan aktual, target yang dibekukan sebelum gangguan | [reports/README.md](../reports/README.md) dan perintah baseline di README |
| [reports/alert-proof.json](../reports/alert-proof.json), [recovery.json](../reports/recovery.json) | Alert nyata firing diterima Prometheus/Alertmanager, timestamp deteksi/pemulihan, traffic sehat setelah PostgreSQL hidup kembali | Jalur proof alert di [reports/README.md](../reports/README.md) |
| [reports/deployment-proof.json](../reports/deployment-proof.json) | Pergantian image A→B→A, Pesanan/retry terbaca, identitas volume/skema tetap, kegagalan image/readiness ditolak | [runbook deployment](deployment.md) dengan `scripts/prove_deployment.py` |
| [reports/database-outage.json](../reports/database-outage.json) | PostgreSQL benar-benar berhenti saat traffic, API `503` tanpa konfirmasi palsu, pemulihan + retry tepat satu Pesanan per kunci | `uv run --frozen python scripts/prove_database_outage.py --output reports/database-outage.json` setelah membaca [runbook](database-outage.md) |
| [reports/broken-release.json](../reports/broken-release.json) | Image rusak lokal terkontrol menyebabkan error/metric/alert, rollback memulihkan layanan, Pesanan dan kapasitas tetap benar | `uv run --frozen python scripts/prove_broken_release.py` sesuai [runbook rilis rusak](broken-release.md) |
| [docs/demo/broken-release.cast](demo/broken-release.cast), [docs/demo.md](demo.md) | Rekaman terminal nyata yang memperlihatkan kegagalan, deteksi, rollback, kondisi sehat, pemeriksaan Pesanan | Putar dengan `asciinema play docs/demo/broken-release.cast`; ulangi perintah di [runbook](broken-release.md) |
| [docs/postmortem-broken-release.md](postmortem-broken-release.md) | Postmortem satu insiden terkontrol: dampak, timeline, penyebab, pemulihan, pencegahan, batas | Bandingkan tabel dengan `reports/broken-release.json` |
| [reports/verification.md](../reports/verification.md) | Catatan perintah dan hasil saat menjalankan ulang setup/smoke panduan akhir dari proyek Compose terisolasi serta test correctness | Jalankan ulang langkah yang tercatat; tidak mereset volume pengguna |
| [monitoring/grafana/dashboards/ticket-lab.json](../monitoring/grafana/dashboards/ticket-lab.json), [monitoring/prometheus/alerts.yaml](../monitoring/prometheus/alerts.yaml) | Dashboard dan aturan alert yang diterbitkan sama dengan yang diprovisi/dipakai eksperimen | File Grafana di-mount `compose.yaml` dan dicocokkan dengan API Grafana; hash aturan sama dengan target beku, `database-outage.json`, dan `broken-release.json` |

## Batas interpretasi

- Semua pengukuran berasal dari jendela lokal pendek pada satu mesin, satu worker API, dan beban sintetis. Hasil bukan uptime produksi, proyeksi SLO bulanan, atau jaminan kapasitas.
- Keberhasilan klien memakai seluruh percobaan valid sebagai denominator, termasuk timeout, koneksi gagal, error server, penolakan bisnis, dan respons tak sesuai. Dashboard hanya melihat respons yang teramati server; latency klien memakai nearest-rank dari request sukses dan dapat berbeda dari quantile histogram.
- Fault injection eksperimen adalah artifak terkontrol berlabel (misalnya image lokal `io.ticket-lab.experiment=broken-release`), bukan perilaku aplikasi normal atau image rilis CI. Jangan menyajikan rekaman eksperimen sebagai bug produksi.
- Prometheus menyimpan riwayat lokal dua jam selama container hidup; `docker compose down` mempertahankan named volume PostgreSQL tetapi menghapus container/riwayat metrics. Cleanup eksperimen menghentikan proyek miliknya tanpa menghapus volume; nama volume tercatat di laporan dan sengaja dipertahankan.
- Deployment/rollback API mempertahankan data PostgreSQL, tetapi bukan backup/restore, perbaikan data rusak, high availability, atau rollback migrasi skema yang tidak kompatibel. Rollback bersifat manual lewat operator.
- Gerbang keamanan CI memeriksa secret dan kerentanan HIGH/CRITICAL yang dikenali scanner pada versi database saat run; lulus scanner bukan jaminan bebas kerentanan atau bukti perilaku fungsional image. GHCR publik, log Actions, dan database advisori adalah layanan eksternal dengan batas/kebijakan penyedia masing-masing.
