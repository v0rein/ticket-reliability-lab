# Baseline lokal dan proof alert

Semua hasil di sini berasal dari traffic HTTP dan layanan monitoring lokal yang berjalan, bukan uptime produksi atau proyeksi bulanan. File JSON adalah bukti utama; pembulatan di tabel hanya untuk dibaca manusia.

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

Waktu deteksi/pemulihan pengulangan boleh berbeda. Proof ini menguji jalur alert singkat; investigasi database dan rollback rilis yang lengkap tetap berada pada tiket 06 dan 07.

## Proof deployment dan rollback API

`deployment-proof.json` adalah output self-check host `scripts/prove_deployment.py`. Laporan mencatat image/revisi aktual, hasil HTTP Pesanan dan retry, identitas PostgreSQL/volume, hash skema, serta penolakan image dan deployment tidak sehat. Perintah pengulangan terdapat di [runbook deployment](../docs/deployment.md).

Proof memakai dua image CI dengan kode API/skema yang sama. Ini membuktikan pergantian image dan persistensi pada skema tersebut, bukan keamanan rollback untuk migrasi yang memutus kompatibilitas. Proyek proof terpisah dari baseline/monitoring; volume proof dipertahankan setelah penghentian dan namanya dicatat di laporan.

## Eksperimen PostgreSQL terputus

`database-outage.json` mencatat baseline image saat eksperimen, target yang dibekukan sebelum fault, traffic klien, metrics/log/alert nyata, waktu deteksi/pemulihan, dan pemeriksaan Pesanan/retry setelah pemulihan. Pengulangan dan batas cleanup terdapat di [runbook database terputus](../docs/database-outage.md). Bukti ini terpisah dari proof alert awal dan tidak menimpa baseline historis.
