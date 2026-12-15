# 03: Ukur dampak pengguna dan tetapkan baseline

**What to build:** Operator dapat melihat kesehatan layanan dari dampak terhadap request pengguna, menjalankan beban lokal yang dapat diulang, dan menetapkan target eksperimen berdasarkan baseline nyata.

**Blocked by:** 02: Pesan Tiket secara atomik dan idempoten.

**Status:** ready-for-agent
**Implemented:** `f9622b3`

- [ ] Prometheus, Grafana, dan Alertmanager berjalan bersama layanan lokal; metrics API dan log JSON dapat diamati.
- [ ] Dashboard menampilkan keberhasilan request, latency, dan error database; secret dan data sensitif tidak masuk log atau label metrics. Identitas Pesanan dan kunci idempotensi tidak menjadi label metrics dengan cardinality tak terbatas.
- [ ] Beban lokal yang dapat diulang mencakup operasi valid dan pemesanan; data uji mencukupi sehingga kapasitas habis tidak menyamarkan kegagalan layanan.
- [ ] Laporan baseline mencatat mesin, versi image, ukuran data, pola beban, concurrency, durasi, serta p50/p95/p99. Timeout dan kegagalan dilaporkan terpisah dari latency request sukses.
- [ ] Rasio keberhasilan memasukkan error server, timeout, dan kegagalan koneksi dalam denominator percobaan valid; penolakan bisnis yang diharapkan dilaporkan terpisah.
- [ ] Setelah baseline, target latency, keberhasilan, kriteria sehat, dan aturan alert ditetapkan serta dicatat sebelum eksperimen gangguan. Target bukan hasil yang disesuaikan setelah eksperimen.
- [ ] Gangguan terkontrol membuktikan aturan alert aktif, diterima Alertmanager, dan kembali sehat setelah pemulihan; bukti tidak hanya berupa konfigurasi yang terbaca.
- [ ] Timestamp gangguan, alert, dan pemulihan dapat dibandingkan untuk menghitung waktu deteksi dan pemulihan dengan definisi konsisten.
- [ ] Lingkungan dapat dipulihkan dan pemeriksaan normal kembali lulus setelah pengujian.

## Testing Decisions

Pertahankan HTTP sebagai seam aplikasi. Uji metrics dan alert melalui permukaan eksternal Prometheus/Alertmanager dan traffic nyata, bukan mock nilai metrics atau screenshot yang direkayasa. Gunakan eksperimen baseline lokal berukuran terbatas; laporkan parameter dan angka aktual.

## Scope

Tidak ada distributed tracing atau klaim uptime produksi/bulanan. Bukti eksperimen database dan rilis rusak yang lengkap berada pada tiket 06 dan 07.
