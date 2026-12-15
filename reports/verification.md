# Verifikasi akhir panduan dan smoke test

Catatan eksekusi ulang pada 2026-12-15 UTC memakai panduan akhir (README + `docs/portfolio.md`) dari proyek Compose terisolasi. Semua angka di bawah adalah output perintah yang benar-benar dijalankan; bukan perkiraan. Stack memakai volume terpisah; tidak ada volume pengguna yang dihapus.

## Lingkungan dan batas

- Windows 11; Docker engine `29.10.1`, context `desktop-linux`, Compose v2.
- Python proyek `3.13.13` dari `.venv`; `uv run --frozen` tersedia di host (`uv` lokal `0.9.8`, sedangkan builder/test Docker dipatok `uv 0.13.15` sesuai `Dockerfile`; prasyarat host baru tetap `uv ≥ 0.13.4` di README).
- Proyek Compose isolasi: `ticket-lab-final-verify` (port default loopback 8000/3000/9090/9093, named volume sendiri).
- Eksperimen rilis rusak memakai proyek terisolasi sendiri dengan port acak; tidak menyentuh stack smoke atau volume lain.

## Setup dan smoke demo

`docker compose -p ticket-lab-final-verify up --build --wait` selesai dengan exit `0`; semua container sehat. Perintah API mengikuti bagian README:

| Perintah | Hasil nyata |
| --- | --- |
| `curl --fail http://127.0.0.1:8000/readyz` | `200 {"status":"ready"}` |
| `curl --fail http://127.0.0.1:8000/acara` | `200 [{"id":1,"nama":"DevSecOps Local","kapasitas_tiket":100}]` |
| `POST /pesanan` dengan `Idempotency-Key: portfolio-final-verify-20261215`, body `{"acara_id":1}` | `201 {"id":"152c2f93-7f8e-446f-afe3-376329721b99","acara_id":1}` |
| Replay POST kunci dan body yang sama | `200` dengan `id` sama (`152c2f93-…`) |
| POST kunci sama dengan `{"acara_id":900003}` | `409 {"detail":"kunci_idempotensi_berbeda"}` |
| `curl --fail http://127.0.0.1:8000/pesanan/152c2f93-7f8e-446f-afe3-376329721b99` | `200 {"id":"152c2f93-…","acara_id":1}` |
| `GET /metrics` | Memuat `ticket_lab_http_requests_total{method="POST",outcome="success",route="/pesanan"} 2.0` dan `business_rejection` untuk conflict; label hanya method/outcome/route templat |
| `GET http://127.0.0.1:9090/api/v1/alerts` | `{"status":"success","data":{"alerts":[]}}` |
| `GET http://127.0.0.1:9090/api/v1/rules` | Tiga aturan `TicketLabRequestFailures`, `TicketLabSlowResponses`, `TicketLabUnavailable` termuat, state `inactive` |
| `GET http://127.0.0.1:3000/api/search?type=dash-db` dan `/api/dashboards/uid/ticket-lab` | Dashboard `ticket-lab` terprovisi; objek `uid`/`title`/`panels` sama dengan `monitoring/grafana/dashboards/ticket-lab.json` (`True`, 5 panel) |
| Query tiap target panel dashboard ke Prometheus API | Semua 7 target merespons `status=success`; panel firing alerts mengembalikan 0 seri karena memang tidak ada alert aktif |
| Hash `monitoring/prometheus/alerts.yaml` | `2c3934661890a571db10b86e409b270876f7942b34c09382950dad9532966a6d`; sama dengan `reports/targets.json`, `database-outage.json.frozen.rules_sha256`, dan `broken-release.json.frozen.rules_sha256` |

Baseline singkat terhadap Acara `900003` (kapasitas 100.000) pada stack isolasi:

```sh
uv run --frozen python scripts/baseline.py --url http://127.0.0.1:8000 --acara-id 900003 --duration 2 --concurrency 2 --timeout 3 --output C:/Users/dioni/AppData/Local/Temp/opencode/verify-baseline.json
```

Hasil: `baseline_eligible=true`, 190/190 percobaan sukses, 0 timeout/koneksi gagal/error server/penolakan bisnis/respons tak sesuai, p50 19,2 ms, p95 34,5 ms, p99 40,1 ms. Output berada di direktori temp, bukan pengganti `reports/baseline.json`.

Cleanup: `docker compose -p ticket-lab-final-verify down` menghentikan/menghapus container dan network proyek; named volume `ticket-lab-final-verify_postgres_data` masih ada saat diperiksa dengan `docker volume ls`.

## Eksekusi ulang demo rilis rusak

`scripts/prove_broken_release.py` dijalankan ulang dengan image rusak lokal `sha256:7ebd15f9dd4f716f512d9b23cc85ab1a3226d39072ea1a3991f65edd44534d66` dan laporan Trivy yang `ArtifactName`-nya cocok; eksekusi direkam ke `docs/demo/broken-release.cast`. Waktu 12:33:06–12:36:08 UTC:

- exit `0`, laporan `reports/broken-release.json` berstatus `success=true`;
- baseline 868/868 sukses, p95 40,0 ms; target dan hash aturan dibekukan sebelum fault;
- fault terkontrol: `POST /pesanan` → `503 controlled_broken_release`, `/readyz` tetap `200`, Pesanan lama terbaca;
- alert `TicketLabRequestFailures` teramati firing/active 1,34 detik setelah deploy rusak selesai;
- traffic insiden 4.958 percobaan: 1.966 sukses (39,65%), 1.847 `server_error`, 1.145 `connection_error`, 0 timeout;
- rollback eksplisit ke image GHCR baik selesai 6,83 detik;
- sehat 3,20 detik setelah rollback selesai (26,55 detik sejak fault); recovery 384/384 sukses; alert clear;
- correctness: replay Pesanan lama `200` identitas sama, kunci baru `201`, Acara kapasitas 2 penuh menolak pembelian ketiga `409 kapasitas_habis`;
- rekonsiliasi 2.420 POST tidak pasti: satu baris per kunci, Pesanan/terjual 682 → 3.102, audit ID salah 0;
- ID database sebelum = sesudah; cleanup menghentikan container dengan `volume_deleted=false` dan volume dipertahankan.

## Pemeriksaan statis dan test correctness setelah eksperimen

Dijalankan dari root repository setelah perubahan kode proof terakhir:

```sh
uv run --frozen mypy
uv run --frozen ruff check src scripts tests
docker compose -f compose.test.yaml build tests
docker compose -f compose.test.yaml run --rm tests
docker compose -f compose.test.yaml down
```

Hasil: `mypy` sukses tanpa isu pada 9 file sumber; `ruff` lulus; suite penuh Linux Compose **65 passed, 1 warning** (warning deprecation `httpx`/Starlette dari dependency, bukan kegagalan), exit `0`. Suite mencakup test HTTP kapasitas, idempotensi, konflik kunci, request serentak, replay pada kapasitas penuh, kegagalan commit, respons hilang, restart API, readiness, telemetry, baseline, serta gerbang/route broken release, sehingga correctness kapasitas dan idempotensi tetap lulus setelah eksperimen.

Stack test dihentikan dengan `docker compose -f compose.test.yaml down` (bukan `down --volumes`); database test disposable dikelola test sendiri. Stack smoke `ticket-lab-final-verify` dan proyek eksperimen sudah dihentikan tanpa menghapus volume.

## Link dan secret check

Pemeriksaan tautan Markdown lokal (path relatif dari file) dijalankan setelah dokumen final: 67 tautan lokal diperiksa, 0 hilang; file cast tervalidasi sebagai asciinema v2 JSONL dengan 14 event. Workspace secret scan memakai image Gitleaks yang sama dengan CI (`v8.30.1`, digest `c00b…`) tanpa ignore file/inline allow: **0 findings**, exit `0` (37,39 MB dipindai). Tidak ada secret nyata yang disimpan; fixture secret CI bersifat sintetis/nonfungsional dan dibuat saat run. Binary `asciinema` tidak terpasang di host verifikasi, sehingga pemutaran visual cast belum dijalankan; format cast divalidasi secara terprogram.
