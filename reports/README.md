# Baseline lokal dan proof alert

Semua hasil di sini berasal dari traffic HTTP dan layanan monitoring lokal yang berjalan, bukan uptime produksi atau proyeksi bulanan. File JSON adalah bukti utama; pembulatan di tabel hanya untuk dibaca manusia. Indeks lengkap ada di [panduan portofolio](../docs/portfolio.md); interpretasi insiden rilis rusak ada di [postmortem](../docs/postmortem-broken-release.md), rekaman nyatanya di [docs/demo.md](../docs/demo.md), dan hasil eksekusi ulang panduan akhir di [verification.md](verification.md).

## Lingkungan dan sumber bukti

- `environment.json`: Windows 11, Intel Core i7-13700H, RAM host 16.890.519.552 byte; Docker 20 logical CPU dan 8.181.673.984 byte RAM. Identitas image dan hash sumber tercatat di file tersebut.
- Data awal: dua Acara, dua Pesanan, ukuran database 7.911.091 byte. Acara khusus baseline memiliki Kapasitas Tiket 100.000 dan belum terjual sebelum pengukuran.
- `baseline.json`: empat worker HTTP persisten, bergantian daftar Acara dan pemesanan dengan kunci unik, tanpa retry. Penjadwalan lima detik; seluruh request yang masih berjalan ditunggu dan tetap dihitung.
- `targets.json`: baseline SHA-256, aturan alert SHA-256, waktu pembekuan, formula kalibrasi, serta kriteria sehat yang ditetapkan sebelum gangguan.
- `alert-proof.json`: snapshot API Prometheus/Alertmanager, timestamp UTC dan durasi monotonic proof nyata.
- `recovery.json`: jendela verifikasi dua detik, concurrency empat, setelah PostgreSQL dihidupkan kembali.

Mesin juga menjalankan editor/browser dan Docker Desktop; tidak ada klaim bahwa mesin sepenuhnya idle. Ukuran data dan jumlah Pesanan bertambah karena traffic pemesanan nyata. Menjalankan ulang tidak boleh mereset penjualan atau menghapus volume pengguna.

## Baseline terukur

| Ukuran | Hasil |
| --- | --- |
| Durasi aktual termasuk draining | 5,006521 detik |
| Percobaan valid / sukses | 1.342 / 1.342 |
| Timeout / koneksi gagal / error server | 0 / 0 / 0 |
| Penolakan bisnis / respons tak sesuai | 0 / 0 |
| Keberhasilan klien | 100% |
| Latency sukses p50 | 14,249 ms |
| Latency sukses p95 | 22,202 ms |
| Latency sukses p99 | 29,089 ms |

Denominator mencakup seluruh percobaan valid, termasuk kegagalan transport dan penolakan bisnis. Percentile nearest-rank hanya memakai latency sukses; kegagalan tidak dihapus dari rasio keberhasilan. Laporan juga memisahkan kedua operasi agar agregat tidak menyembunyikan operasi yang gagal.

## Target yang dibekukan

Target dibekukan pada `2026-12-14T21:48:28.922Z`, sebelum permintaan menghentikan database pada `2026-12-14T21:50:49.846Z`.

- Keberhasilan klien minimal 99% pada jendela verifikasi lokal dua detik, concurrency empat.
- p95 sukses maksimal 90 ms: empat kali baseline p95, dibulatkan ke atas per 10 ms, dengan batas bawah 50 ms untuk noise penjadwalan lokal.
- Tidak ada penolakan bisnis atau respons tak sesuai; kedua operasi harus teramati dan API harus ready.
- Tidak ada alert TicketLab yang firing di Prometheus atau aktif di Alertmanager setelah pemulihan.
- Aturan alert memakai window 10 detik, evaluasi/scrape satu detik dan `for: 2s`: rasio respons gagal di atas 1%, p95 respons sukses di atas 90 ms, atau target scrape API tidak tersedia.

Rasio alert/dashboard hanya mengukur respons yang terlihat server. Timeout/koneksi gagal dari sisi klien tetap memerlukan laporan beban. Quantile histogram server bukan angka yang sama dengan percentile klien. Headroom dan window singkat ini adalah kalibrasi lab, bukan target produksi yang tervalidasi secara statistik.

## Proof gangguan dan pemulihan

Empat worker mengirim traffic HTTP nyata ketika PostgreSQL dihentikan. Target serta hash aturan sudah disimpan sebelum fault injection; tidak ada metric atau state dashboard yang disuntikkan untuk membuat alert terlihat aktif.

| Kejadian | UTC / durasi |
| --- | --- |
| Perintah stop diminta | 2026-12-14T21:50:49.846Z |
| Perintah stop selesai; awal clock deteksi | 2026-12-14T21:50:50.447Z |
| Prometheus firing pertama teramati | 2026-12-14T21:51:01.089Z |
| Alert diterima Alertmanager, state active | 2026-12-14T21:51:01.089Z |
| Waktu deteksi sejak stop selesai | 10,642457 detik |
| PostgreSQL kembali healthy | 2026-12-14T21:51:04.272Z |
| Jendela traffic sehat selesai | 2026-12-14T21:51:06.843Z |
| Kedua API alert sudah clear | 2026-12-14T21:51:10.903Z |
| Waktu pemulihan sejak stop selesai | 20,456051 detik |

Watcher mengamati API setiap 250 ms; timestamp firing adalah observasi eksternal pertama, bukan `activeAt` awal pending. Snapshot juga menyimpan `startsAt` dan state Alertmanager sebagai bukti penerimaan. Receiver hanya `local-ui`; ini bukan bukti pengiriman email/Slack.

Traffic proof mencatat 242 respons sukses dan 20 error server, tanpa timeout, koneksi gagal, penolakan bisnis, atau respons tak sesuai. Jendela pemulihan terpisah menghasilkan 439/439 sukses dalam 2,014457 detik, p95 28,148 ms, memenuhi target 90 ms. PostgreSQL dipulihkan tanpa menghapus named volume.

## Mengulang secara terbatas

1. Jalankan setup dan baseline dari README root menggunakan Acara khusus dengan sisa kapasitas cukup. Simpan hasil baru dengan nama berbeda; jangan menimpa baseline lama yang menjadi dasar target dan hash bukti ini.
2. Evaluasi hasil baseline, simpan target sebelum gangguan, sesuaikan aturan jika memang menguji lingkungan baru, kemudian validasi dan reload:

   ```sh
   docker compose exec -T prometheus promtool check config /etc/prometheus/prometheus.yaml
   curl --fail -X POST http://127.0.0.1:9090/-/reload
   ```

3. Pastikan API ready, scrape healthy, dan tidak ada alert TicketLab aktif. Pada terminal traffic, jalankan beban lokal terbatas:

   ```sh
   uv run --frozen python scripts/baseline.py --url http://127.0.0.1:8000 --acara-id 900003 --duration 30 --concurrency 4 --timeout 3 --output reports/fault-repeat.json
   ```

4. Pada terminal operator, catat UTC sebelum/sesudah stop, lalu periksa API sampai alert `TicketLabRequestFailures` berstatus firing dan diterima Alertmanager. Batasi observasi 30 detik; jika tidak teramati, catat kegagalan, bukan memperpanjang tanpa batas.

   ```sh
   docker compose stop postgres
   curl --fail http://127.0.0.1:9090/api/v1/alerts
   curl --fail 'http://127.0.0.1:9093/api/v2/alerts?active=true&silenced=false&inhibited=false'
   ```

5. **Selalu jalankan pemulihan, termasuk bila langkah sebelumnya gagal.** Tunggu database healthy dan periksa API:

   ```sh
   docker compose start postgres
   docker compose up -d --wait postgres
   curl --fail http://127.0.0.1:8000/readyz
   uv run --frozen python scripts/baseline.py --url http://127.0.0.1:8000 --acara-id 900003 --duration 2 --concurrency 4 --timeout 3 --output reports/recovery-repeat.json
   ```

6. Bandingkan hasil dengan target yang sudah dibekukan, lalu periksa kedua API alert sampai clear, maksimal 30 detik. Recovery memerlukan traffic sehat dan alert resolved, bukan sekadar database hidup atau traffic berhenti. Simpan hasil gagal apa adanya.

Waktu deteksi/pemulihan pengulangan boleh berbeda. Proof ini menguji jalur alert singkat; investigasi database dan rollback rilis lengkap tercatat pada bagian eksperimen di bawah serta [docs/database-outage.md](../docs/database-outage.md) dan [docs/broken-release.md](../docs/broken-release.md).

## Proof deployment dan rollback API

`deployment-proof.json` adalah output self-check host `scripts/prove_deployment.py`. Laporan mencatat image/revisi aktual, hasil HTTP Pesanan dan retry, identitas PostgreSQL/volume, hash skema, serta penolakan image dan deployment tidak sehat. Perintah pengulangan terdapat di [runbook deployment](../docs/deployment.md).

Proof memakai dua image CI dengan kode API/skema yang sama. Ini membuktikan pergantian image dan persistensi pada skema tersebut, bukan keamanan rollback untuk migrasi yang memutus kompatibilitas. Proyek proof terpisah dari baseline/monitoring; volume proof dipertahankan setelah penghentian dan namanya dicatat di laporan.

## Eksperimen PostgreSQL terputus

`database-outage.json` mencatat baseline image saat eksperimen, target yang dibekukan sebelum fault, traffic klien, metrics/log/alert nyata, waktu deteksi/pemulihan, dan pemeriksaan Pesanan/retry setelah pemulihan. Pengulangan dan batas cleanup terdapat di [runbook database terputus](../docs/database-outage.md). Bukti ini terpisah dari proof alert awal dan tidak menimpa baseline historis.

Hasil aktual run final 2026-12-15 UTC: 3.000 percobaan valid, 2.934 sukses, 58 `server_error`, 8 timeout; alert teramati 8,17 detik setelah PostgreSQL berhenti; pemulihan lengkap termasuk traffic sehat dan alert resolved 48,06 detik; 33 POST tidak pasti direkonsiliasi menjadi tepat satu Pesanan per kunci (terjual/Pesanan 1.764 → 1.797); container dihentikan dengan `volume_deleted: false`.

## Eksperimen rilis rusak

`broken-release.json` adalah output final `scripts/prove_broken_release.py` yang juga direkam di [docs/demo/broken-release.cast](../docs/demo/broken-release.cast). Image baik yang dipakai adalah digest CI `ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450` (revisi `fede5e15…`); image rusak adalah ID lokal `sha256:7ebd15f9dd4f716f512d9b23cc85ab1a3226d39072ea1a3991f65edd44534d66` berlabel `io.ticket-lab.experiment=broken-release`, bukan image CI. Scan Trivy image rusak: 0 HIGH, 0 CRITICAL, 0 temuan; `ArtifactName` laporan scan cocok dengan ID image rusak.

- Lingkungan/proyek: proyek Compose terisolasi `ticket-lab-broken-proof-711d1bd84b9d47a2860ab417435ae622`, port loopback acak, satu worker API, image monitoring/database terpatok di Compose.
- Parameter: baseline 5 detik concurrency 4 (Acara `900008` kapasitas 100.000); traffic insiden 25 detik concurrency 2 tanpa retry; recovery/pasca-cleanup 2 detik concurrency 4; timeout 3 detik. Target sehat (≥99% sukses, p95 sukses ≤90 ms, tanpa penolakan bisnis/respons tak sesuai, kedua operasi teramati, alert clear, ready) dibekukan sebelum fault; hash `monitoring/prometheus/alerts.yaml` `2c3934661890…` sama dengan `targets.json` dan eksperimen database.
- Hasil aktual:

| Ukuran | Hasil |
| --- | --- |
| Baseline (5 detik, c4) | 868/868 sukses (100%), p95 40,0 ms |
| Traffic insiden (25 detik, c2) | 4.958 percobaan: 1.966 sukses (39,65%), 1.847 `server_error`, 1.145 `connection_error`, 0 timeout |
| Deteksi `TicketLabRequestFailures` | 1,34 detik setelah deploy rusak selesai; teramati di Prometheus firing dan Alertmanager active |
| Rollback eksplisit ke image baik | selesai 6,83 detik; image sebelum/sesudah dan revisi tercatat di `broken_deploy`/`rollback_deploy` |
| Waktu sehat | 3,20 detik setelah rollback selesai; 26,55 detik setelah fault mulai; recovery 384/384 sukses, alert clear |
| Pemeriksaan Pesanan/kapasitas | Pesanan sebelum insiden tetap terbaca dan replay `200` identitas sama; kunci baru `201`; Acara kapasitas 2 penuh → kunci ketiga `409 kapasitas_habis` |
| Rekonsiliasi | 2.420 POST tidak pasti menjadi tepat satu baris per kunci; Pesanan/terjual 682 → 3.102 (+2.420); audit salah ID = 0 |
| Database/cleanup | ID database sebelum = sesudah `e578086b…`; container dihentikan, `volume_deleted: false`, volume `ticket-lab-broken-proof-711d…_postgres_data` dipertahankan |

Koneksi gagal pada traffic insiden tercatat agregat bersama penggantian container API dan tidak diklaim semuanya berasal dari route `503`; seluruh percobaan tetap masuk denominator. Pengulangan, persistensi evidence, dan batas cleanup ada di [runbook rilis rusak](../docs/broken-release.md). Angka ini hanya berlaku untuk jendela lokal tersebut, bukan uptime produksi; analisis lengkap ada di [postmortem](../docs/postmortem-broken-release.md).

## Bukti CI dan verifikasi panduan

- [ci-evidence.md](ci-evidence.md) merangkum run GitHub Actions publik yang diamati: run normal lulus ([49470259198](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49470259198)) dengan image digest `84abb90f…6f450`, penolakan fixture secret ([49468170331](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170331)) oleh Gitleaks (`leaks found: 1`), dan penolakan fixture dependency ([49468170429](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170429)) oleh Trivy. `docs/security-ci.md` menjelaskan kebijakan, pin scanner, biaya/batas GitHub, dan cara mengulang.
- [verification.md](verification.md) mencatat perintah dan hasil nyata saat menjalankan ulang setup/smoke dari proyek Compose terisolasi memakai panduan akhir, verifikasi dashboard Grafana/aturan alert, baseline singkat, serta test correctness setelah eksperimen. Sumber bukti utama tetap file JSON di direktori ini, bukan angka yang diperkirakan.
