# Eksperimen PostgreSQL terputus

Eksperimen ini menjalankan PostgreSQL, API image CI, Prometheus, dan Alertmanager dalam proyek Compose unik. Ia tidak memakai database development atau mengubah endpoint produksi. Scope: gangguan sementara dan pemulihan lokal, bukan kehilangan data permanen, restore backup, atau high availability.

## Prasyarat dan eksekusi

Docker Desktop Linux containers harus berjalan dengan context engine lokal. Periksa `docker context show` sebelum eksekusi. Gunakan Python 3.13, dependency development dari lockfile, serta uv yang sudah mendapat patch sesuai README. Registry image dan database monitoring memerlukan koneksi internet saat belum tersedia lokal.

```sh
uv run --frozen python scripts/prove_database_outage.py --output reports/database-outage.json
```

Script memilih nama proyek dan port loopback sendiri. Default image adalah digest CI yang telah dipakai dalam proof deployment; `--image` menerima digest canonical repository GHCR yang sama. Mengganti image tidak otomatis membuktikan kompatibilitas atau kelayakan CI-nya: cocokkan digest dengan job release yang sukses terlebih dahulu.

Jangan memakai Python `-O` atau `PYTHONOPTIMIZE`: self-check membutuhkan assertion aktif. Simpan hasil lama dengan nama lain sebelum menjalankan ulang karena output diganti. Jika target tidak tercapai, pertahankan laporan gagal dan perbaiki penyebabnya; jangan mengubah target sesudah fault agar hasil menjadi lulus.

## Urutan dan batas pengukuran

1. Script membuat proyek terisolasi dan data Acara khusus dengan kapasitas besar untuk traffic, serta Acara kapasitas dua untuk pemeriksaan correctness.
2. Baseline lima detik mengukur daftar Acara dan pembuatan Pesanan dengan concurrency empat. Kriteria sehat mengikuti target yang sudah ada: keberhasilan klien minimal 99%, p95 sukses maksimal 90 ms, kedua operasi teramati, tanpa penolakan bisnis atau respons tak sesuai.
3. Script menyimpan baseline, target, hash konfigurasi, dan waktu pembekuan sebelum menghentikan PostgreSQL. Baseline pada image/mesin saat ini harus memenuhi target; tidak ada kalibrasi ulang setelah insiden.
4. Traffic valid tetap berjalan saat PostgreSQL berhenti. API harus menunjukkan readiness `503` dan tidak mengonfirmasi pemesanan saat database tidak tersedia. Metrics, log JSON, serta alert berasal dari layanan nyata.
5. Script mencatat firing pertama yang teramati di Prometheus dan penerimaan Alertmanager. Waktu `activeAt` awal pending bukan waktu deteksi. Observasi berbatas; alert yang tidak teramati merupakan kegagalan proof.
6. PostgreSQL yang sama dihidupkan kembali dan seluruh traffic insiden ditunggu selesai. Laporan menyimpan kunci dan body POST dengan hasil timeout, koneksi gagal, error server, atau respons tak sesuai. Semua POST tidak pasti di-retry dengan kunci/body semula, dibaca melalui HTTP, dan di-replay: identitas harus sama. Audit PostgreSQL read-only memeriksa satu row per kunci serta perubahan jumlah Pesanan sama dengan perubahan tiket terjual; traffic tidak berjalan selama audit. Proof wajib mencakup sedikitnya satu POST timeout nyata, bukan hanya GET timeout atau `503` yang diketahui.
   Pesanan sebelum gangguan juga harus tetap terbaca. Kasus `503` pada Acara kapasitas dua diuji terpisah; pembelian ketiga harus ditolak setelah retry, sehingga penurunan kapasitas ganda tidak tertutup kapasitas besar.
7. Traffic sehat dan correctness diperiksa lagi setelah kendali gangguan dilepas. Pemulihan lengkap mensyaratkan readiness, jendela traffic sesuai target, dan alert TicketLab sudah clear pada kedua API monitoring.

Laporan beban memasukkan seluruh percobaan valid dalam denominator: error server, timeout, koneksi gagal, penolakan bisnis, dan respons tak sesuai. Latency p50/p95/p99 hanya memakai request sukses; kegagalan tetap dilaporkan terpisah. Dashboard/metrics server tidak dapat menggantikan denominator klien.

Kunci dalam `uncertain_posts` adalah identitas sintetis beban untuk rekonsiliasi, bukan secret atau label metrics. Laporan lama yang tidak memuat kunci timeout tidak dapat direkonsiliasi secara retroaktif; jalankan eksperimen baru. Rasio insiden asli tidak dihitung ulang sebagai sukses setelah retry.

Clock deteksi dan pemulihan dimulai setelah perintah stop selesai; timestamp permintaan stop juga dicatat. Waktu deteksi berakhir pada firing pertama yang diamati, sedangkan waktu pemulihan mencakup pemulihan database, verifikasi traffic sehat, dan alert resolved. Angka hanya berlaku untuk jendela dan beban lokal yang dicatat.

## Cleanup dan kegagalan

Script berusaha menghidupkan kembali PostgreSQL pada jalur cleanup sekalipun pemeriksaan gagal. Hanya proyek milik eksperimen yang dihentikan di akhir, tanpa menghapus named volume. Nama volume tersisa tercatat dalam laporan untuk pemeriksaan atau penghapusan manual yang disengaja setelah bukti tidak diperlukan.

Jika proses dihentikan paksa sehingga cleanup tidak sempat berjalan, gunakan nama proyek dan port dari laporan yang sudah tersimpan. Set `API_IMAGE` ke digest dalam laporan, lalu periksa dan pulihkan proyek tersebut secara eksplisit:

```sh
docker compose -p NAMA_PROYEK_DARI_LAPORAN -f compose.database-experiment.yaml ps -a
docker compose -p NAMA_PROYEK_DARI_LAPORAN -f compose.database-experiment.yaml start postgres
```

Ekspor `API_IMAGE`, `API_PORT`, `PROMETHEUS_PORT`, dan `ALERTMANAGER_PORT` dari nilai dalam laporan sebelum menjalankan command. Ganti nama proyek contoh dengan proyek yang benar-benar dimiliki eksperimen. Jangan menjalankan `down --volumes`, `volume prune`, menghapus Pesanan, atau membuat ulang database untuk menyamarkan kegagalan. Pemulihan yang gagal tetap menghasilkan laporan gagal dan exit nonzero.

Kasus ini membuktikan kegagalan sebelum commit selama database benar-benar berhenti. Respons hilang setelah commit adalah skenario berbeda yang diuji pada tiket 02; tidak boleh menganggap setiap timeout berarti transaksi belum tersimpan.
