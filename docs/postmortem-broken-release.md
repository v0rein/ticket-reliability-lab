# Postmortem insiden terkontrol: rilis rusak membalas 503 pada POST /pesanan

Postmortem ini disusun dari eksperimen lokal terisolasi pada 2026-12-15 UTC. Bukti utama: `reports/broken-release.json`, rekaman terminal `docs/demo/broken-release.cast`, dan runbook `docs/broken-release.md`. Tidak ada pengguna atau layanan produksi yang terdampak.

## Ringkasan

Image API eksperimen lokal dengan label `io.ticket-lab.experiment=broken-release` dipasang pada proyek Compose unik `ticket-lab-broken-proof-711d1bd84b9d47a2860ab417435ae622` sambil traffic HTTP nyata berjalan. Image itu hanya memaksa `POST /pesanan` mengembalikan `503 {"detail":"controlled_broken_release"}`; route lain tetap dari image baik. Alert `TicketLabRequestFailures` teramati firing di Prometheus dan active di Alertmanager 1,34 detik setelah deploy rusak selesai. Operator menjalankan rollback eksplisit ke digest GHCR baik; layanan kembali memenuhi kriteria sehat yang dibekukan 3,20 detik setelah rollback selesai (26,55 detik sejak fault mulai). Seluruh data dan volume PostgreSQL dipertahankan, dan retry atas 2.420 POST yang tidak pasti menghasilkan tepat satu Pesanan per kunci.

## Dampak

Traffic insiden adalah beban valid 25 detik, concurrency 2, timeout 3 detik, tanpa retry otomatis, pada Acara kapasitas besar `900008`. Jendela ini mencakup penggantian container API saat deploy image rusak maupun periode image rusak aktif. Hasil aktualnya dilaporkan apa adanya:

| Ukuran | Hasil |
| --- | --- |
| Percobaan valid | 4.958 |
| Sukses | 1.966 (39,65% keberhasilan klien) |
| Error server (`5xx`) | 1.847 |
| Koneksi gagal klien | 1.145 |
| Timeout | 0 |
| Penolakan bisnis / respons tak sesuai | 0 / 0 |
| Latency sukses p50 / p95 / p99 | 15,6 / 31,8 / 43,0 ms |

Error server berasal dari `POST /pesanan` pada image rusak dan terlihat pada metrics `outcome="server_error", route="/pesanan"`. Koneksi gagal tercatat saat penggantian container API; laporan agregat tidak memisahkan penyebabnya per sub-jendela, sehingga angka tersebut tidak diklaim murni akibat route buatan. Keduanya tetap masuk denominator keberhasilan klien dan tidak dihapus.

Pemeriksaan correctness pada Acara kapasitas 2 (`900009`) sebelum/sesudah gangguan: `GET /readyz` tetap `200 {"status":"ready"}` selama image rusak aktif, Pesanan sebelum rilis rusak tetap terbaca dan retry dengan kunci semula `200` dengan identitas sama. Setelah rollback, kunci yang gagal saat image rusak (`503`) membuat Pesanan baru `201`, replay `200` dengan identitas sama, pembacaan `GET /pesanan/{id}` `200`, dan pembelian ketiga dengan kunci baru ditolak `409 {"detail":"kapasitas_habis"}`. Selama rekonsiliasi beban besar, 2.420 POST tidak pasti di-retry dengan kunci/body semula; audit PostgreSQL menemukan tepat satu baris per kunci, jumlah Pesanan dan Tiket terjual naik sama-sama 2.420 (682 → 3.102).

## Timeline

Waktu dalam UTC. Clock deteksi dan pemulihan memakai monotonic; timestamp absolut dicatat terpisah.

| Waktu | Kejadian |
| --- | --- |
| 12:33:06 | Proof dimulai; validasi laporan Trivy (0 HIGH/CRITICAL, `ArtifactName` cocok), label image, dan proyek baru |
| 12:33:17 | Stack terisolasi siap (PostgreSQL, API image baik, Prometheus, Alertmanager) |
| 12:33:17–12:33:23 | Baseline 5 detik concurrency 4: 868/868 sukses, p95 40,0 ms; target dan hash aturan dibekukan sebelum fault |
| 12:33:23,073 | Traffic insiden dimulai; deploy image rusak melalui `scripts/deploy.py --experiment-image` diminta |
| 12:33:31,578 | Deploy image rusak selesai; clock fault dan deteksi dimulai. Kode fault: `POST /pesanan` → `503 controlled_broken_release` |
| 12:33:32,922 | `TicketLabRequestFailures` teramati firing di Prometheus dan active di Alertmanager, 1,34 detik setelah deploy rusak selesai |
| 12:33:48,093 | Traffic insiden selesai; rollback eksplisit ke image GHCR baik (`sha256:84abb90f…6f450`) diminta |
| 12:33:54,922 | Rollback selesai dalam 6,83 detik; image sebelum/sesudah dan revisi tercatat di laporan |
| 12:33:58,124 | Pemeriksaan data dan traffic sehat 384/384 sukses; alert clear di kedua sumber. Sehat 3,20 detik setelah rollback selesai, 26,55 detik setelah fault |
| 12:36:08,643 | Rekonsiliasi 2.420 kunci selesai; database identik dengan sebelum fault; container proyek dihentikan dan volume PostgreSQL dipertahankan |

## Penyebab

Image rusak adalah artifak eksperimen lokal yang dibangun dari image baik yang sama lalu membungkus hanya route `POST /pesanan` dengan respons `503`. Image diberi label eksperimen, tidak dipublikasikan ke GHCR, dan dipindai Trivy (0 HIGH/CRITICAL) sebelum dipakai. `scripts/deploy.py` hanya menerima image ID lokal tersebut dengan `--experiment-image` pada proyek `ticket-lab-broken-proof-*`. Jadi kegagalan fungsional ini sengaja disuntikkan untuk menguji deteksi dan rollback; image rilis CI yang baik tidak memiliki mutasi ini dan bukan penyebab insiden.

`GET /readyz` tetap `200` selama fault karena readiness hanya memeriksa akses database/kolom, bukan kesehatan semua route bisnis. Ini menjelaskan kenapa alert rasio kegagalan respons dan traffic nyata diperlukan untuk mendeteksi kerusakan jalur pemesanan.

## Deteksi

Aturan `TicketLabRequestFailures` memakai rasio respons gagal di atas 1% pada window 10 detik, evaluasi/scrape 1 detik, `for: 2s`; aturan latency dan target tidak tersedia juga terpasang. Hash `monitoring/prometheus/alerts.yaml` saat eksperimen (`2c3934661890…`) sama dengan target yang dibekukan pada 2026-12-14 dan dipakai proof lain. Firing pertama diamati lewat polling API Prometheus/Alertmanager; waktu `activeAt` pending awal tidak dipakai sebagai waktu deteksi. Alert tidak disuntikkan atau direkayasa dashboard/log.

## Pemulihan dan tindakan

1. Operator menjalankan `scripts/deploy.py` dengan digest image baik sebelumnya tanpa flag eksperimen pada proyek dan port yang sama. Hanya service API diganti; PostgreSQL tidak dihidupkan ulang.
2. Readiness, Pesanan lama, replay, kapasitas, dan kunci yang gagal saat insiden diperiksa melalui HTTP.
3. Traffic sehat 2 detik (384/384 sukses, p95 32,7 ms) memenuhi target beku: keberhasilan minimal 99%, p95 maksimal 90 ms, tanpa penolakan bisnis/respons tak sesuai, kedua operasi teramati, dan tidak ada alert aktif di Prometheus/Alertmanager.
4. Rekonsiliasi dilakukan untuk semua POST tidak pasti pada Acara beban; audit PostgreSQL read-only memastikan satu baris per kunci. Database dibandingkan dengan ID sebelum fault (identitas tetap `e578086b…`), lalu cleanup menghentikan proyek `down` tanpa `-v` dan memastikan volume `ticket-lab-broken-proof-711d…_postgres_data` masih ada. `volume_deleted: false` tercatat.

Durasi pemulihan dilaporkan dalam dua definisi agar tidak tertukar: `rollback_seconds` 6,83 detik adalah durasi perintah rollback; `time_to_healthy_from_rollback_seconds` 3,20 detik sejak rollback selesai sampai traffic sehat dan alert clear; `time_to_healthy_from_fault_seconds` 26,55 detik sejak deploy rusak selesai. Rekonsiliasi data sengaja dihitung setelah clock sehat agar audit 2.420 kunci tidak menggelembungkan angka pemulihan layanan.

## Pencegahan dan batas

Yang sudah ada di repository: gerbang CI menolak secret serta kerentanan HIGH/CRITICAL sebelum image diterbitkan dan hanya job `main` tanpa fixture yang dapat push; `deploy.py` memvalidasi referensi digest/label dan menolak image lokal tanpa flag/proyek eksperimen; setelah rollback, readiness, replay, kapasitas, dan identitas data diperiksa; alert berbasis rasio kegagalan + latency + scrape target tersedia; aturan dan target dibekukan sebelum fault; runbook rollback dan eksperimen mencatat batas serta cleanup volume-preserving.

Kesenjangan yang terlihat dari insiden terkontrol ini:

- CI tidak menguji perilaku bisnis image setelah build; kerusakan fungsional yang lolos dari scanner baru terdeteksi oleh traffic/alert setelah deployment. Perlu smoke test pasca-deploy atau pemeriksaan route bisnis pada lingkungan rilis bila ingin menangkapnya sebelum traffic pengguna.
- Rollback masih manual. Tidak ada rollback otomatis maupun canary di repository ini; kesiapan dan data harus diperiksa operator.
- `/readyz` tidak mendeteksi rusaknya `POST /pesanan`. Alert bergantung pada traffic nyata atau beban sintetis; tanpa traffic, kegagalan route bisa tidak memicu rasio kegagalan.
- Latency/ambang alert dikalibrasi untuk lab lokal (90 ms, window 10 detik), bukan target produksi tervalidasi. Metrics API in-process mengasumsikan satu worker; Prometheus lokal hanya menyimpan dua jam riwayat dan bukan high availability.
- Eksperimen hanya membuktikan satu jenis kegagalan terkontrol pada satu route. Ia tidak membuktikan rollback untuk migrasi skema yang memutus kompatibilitas, pemulihan data rusak, atau keamanan seluruh perubahan kode.
