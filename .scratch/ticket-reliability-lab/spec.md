# Ticket Reliability Lab

Status: Spesifikasi disetujui; implementasi belum dimulai.

## Tujuan dan batas proyek

Portofolio gabungan DevSecOps/Site Reliability Engineer dengan reliability sebagai fokus utama dan keamanan sebagai gerbang deployment. Bangun satu API pemesanan tiket yang dapat didemokan menghadapi rilis rusak, gangguan database, dan perubahan tidak aman.

Target pengerjaan: empat minggu, 8–10 jam per minggu. Sistem berjalan lokal tanpa biaya cloud wajib. Penggunaan GitHub untuk kode dan CI disetujui; kapasitas akun dan batas penggunaan perlu diperiksa sebelum menjalankan workflow. Issue dan spesifikasi tetap memakai Markdown lokal sesuai `docs/agents/issue-tracker.md`.

Hasil merupakan eksperimen reliability lokal, bukan bukti uptime produksi. Keberhasilan dinilai dari hasil pengujian, diagnosis, dan pemulihan yang dapat diulang, bukan jumlah tool.

## Bahasa domain

Gunakan definisi Acara, Tiket, Kapasitas Tiket, dan Pesanan dalam `GLOSSARY.md` di root proyek. Aturan teknis berada di spesifikasi ini, bukan di glossary.

## Cakupan fungsional

- Melihat daftar acara.
- Membuat pesanan untuk satu tiket pada satu acara.
- Melihat pesanan berdasarkan identitasnya.
- Kapasitas tiket setiap acara tetap; jumlah tiket terjual tidak boleh melampauinya.
- Pesanan langsung terkonfirmasi setelah transaksi database berhasil. Tidak ada pembayaran atau reservasi sementara.
- Request ulang dengan kunci idempotensi dan isi yang sama mengembalikan identitas pesanan yang sama, tanpa mengurangi kapasitas lagi.
- Kunci idempotensi yang sama dengan isi berbeda ditolak, bukan diperlakukan sebagai pesanan baru.
- Gangguan database tidak boleh menghasilkan konfirmasi palsu. Jika transaksi berhasil tetapi respons hilang, retry dengan kunci yang sama harus menemukan pesanan yang sudah tersimpan.

Di luar cakupan: frontend kompleks, login, pembayaran, pembatalan pesanan, reservasi sementara, microservice, Kubernetes, distributed tracing, dan klaim ketersediaan produksi.

## Arsitektur dan aliran data

- Python + FastAPI untuk satu layanan API.
- PostgreSQL sebagai sumber kebenaran acara, kapasitas, pesanan, dan hasil idempotensi yang tersimpan.
- Docker Compose menjalankan layanan lokal dan komponen observability.
- Request pemesanan divalidasi API. Pemeriksaan kapasitas, pencatatan pesanan, dan pencatatan idempotensi dilakukan secara atomik di database. Konfirmasi dikirim hanya setelah commit berhasil.
- Request bersamaan tidak boleh melampaui kapasitas atau menggandakan pesanan. Restart API tidak boleh menghapus riwayat idempotensi yang diperlukan untuk retry.
- Prometheus mengambil metrics API; Grafana menampilkan hasil; Alertmanager menangani alert. API menulis log JSON. Secret tidak dicatat di log atau metrics.

## Observability dan pengukuran

Pantau keberhasilan request, latency, dan error database. Dashboard harus membantu menghubungkan rilis atau gangguan dengan dampak pengguna, bukan hanya status container.

Sebelum eksperimen, jalankan baseline pada mesin lokal. Catat spesifikasi mesin, versi image, ukuran data, pola beban, concurrency, durasi, serta kondisi pengujian. Gunakan baseline untuk menetapkan angka target latency, keberhasilan request, dan aturan alert sebelum menjalankan eksperimen gangguan. Jangan menyesuaikan target setelah melihat hasil demi membuat pengujian lulus.

- Keberhasilan request: jumlah operasi uji valid dengan hasil benar dibanding seluruh percobaan operasi valid. Error server, timeout, dan kegagalan koneksi tetap masuk denominator.
- Penolakan bisnis yang diharapkan, seperti kapasitas habis, dilaporkan terpisah dari kegagalan layanan.
- Latency: laporkan setidaknya p50, p95, dan p99 untuk operasi yang diuji; tampilkan timeout dan kegagalan secara terpisah agar tidak tersembunyi di statistik request sukses.
- Waktu deteksi: selisih waktu gangguan dimulai dan alert pertama aktif.
- Waktu pemulihan: selisih waktu gangguan dimulai dan layanan kembali memenuhi kriteria sehat yang ditetapkan sebelum eksperimen. Catat juga waktu tindakan rollback dimulai dan selesai.

Angka target dan hasil belum tersedia. Angka tersebut hanya boleh diisi berdasarkan pengukuran nyata. SLO dan evaluasinya berlaku untuk jendela eksperimen yang dicatat, bukan proyeksi uptime bulanan.

## CI dan gerbang keamanan

GitHub Actions menjalankan test, pemeriksaan keamanan, dan build image. Perubahan yang gagal test atau melanggar kebijakan keamanan tidak boleh menjadi image yang dinyatakan layak untuk deployment.

- Periksa secret dan dependency rentan dengan kebijakan lulus/gagal yang eksplisit.
- Buktikan penolakan pipeline menggunakan fixture terisolasi: secret palsu yang dikenali scanner dan dependency rentan yang sengaja dipilih untuk eksperimen.
- Jangan memakai kredensial nyata, menerbitkan image fixture sebagai rilis normal, atau mengecualikan fixture dari pemeriksaan sehingga demo tampak lulus.
- Simpan output pemeriksaan yang menunjukkan penyebab penolakan. Dokumentasikan versi scanner, database kerentanan bila tersedia, dan kebijakan yang digunakan agar hasil dapat ditafsirkan.
- Tidak ada self-hosted runner yang menerima kode PR eksternal. Workflow dari kontribusi tidak tepercaya tidak mendapat secret deployment.

## Deployment, rollback, dan data

Deployment lokal dilakukan lewat perintah eksplisit, bukan akses otomatis dari GitHub Actions ke mesin pribadi. Gunakan identitas image yang tetap, bukan `latest`, dan catat versi sebelum serta sesudah deployment.

Rollback mengganti image API ke versi baik sebelumnya. Data PostgreSQL dipertahankan; rollback tidak boleh menghapus volume database. Perubahan skema harus kompatibel dengan API sebelum dan sesudah rollback.

Buktikan versi API yang aktif, kondisi layanan, serta keberadaan pesanan sebelum dan sesudah rollback. Rollback API bukan pemulihan database dan tidak memperbaiki data yang sudah rusak.

## Eksperimen dan kriteria penerimaan

| Eksperimen | Tindakan | Bukti kelulusan |
| --- | --- | --- |
| Rilis rusak | Deploy image API dengan kegagalan terkontrol pada jalur yang diuji, sambil menjalankan beban | Error berdampak pada metrics; alert aktif; rollback memulihkan kriteria sehat; versi image dan waktu tercatat |
| Database terputus | Putuskan akses API ke PostgreSQL, kirim request, pulihkan akses, lalu retry dengan kunci sama | Tidak ada konfirmasi palsu; layanan pulih; setiap operasi menghasilkan paling banyak satu pesanan |
| Respons hilang setelah commit | Buat transaksi berhasil tetapi klien tidak menerima konfirmasi, lalu retry dengan kunci sama | Pesanan semula ditemukan; kapasitas tidak berkurang dua kali |
| Kapasitas dan concurrency | Kirim request bersamaan melebihi kapasitas, termasuk beberapa request dengan kunci sama | Jumlah tiket terjual tidak melebihi kapasitas; satu kunci yang sama tidak menghasilkan pesanan ganda |
| Kunci dengan isi berbeda | Gunakan ulang kunci idempotensi untuk isi request berbeda | Request ditolak tanpa membuat atau mengubah pesanan |
| Perubahan tidak aman | Jalankan pipeline pada fixture secret palsu dan dependency rentan secara terpisah | Kedua kasus ditolak oleh pemeriksaan terkait dengan alasan yang dapat dilihat |

Setiap eksperimen mencatat prasyarat, langkah, beban, waktu mulai, hasil, dan cara mengembalikan lingkungan ke kondisi sehat. Pengujian normal harus tetap lulus setelah lingkungan dipulihkan. Hasil gagal tetap dilaporkan; jangan merekayasa dashboard atau log untuk menyamarkannya.

## Rencana empat minggu

1. API, transaksi pemesanan, idempotensi, test konsistensi dan concurrency.
2. Metrics, log JSON, dashboard, alert, baseline beban, dan penetapan target eksperimen.
3. GitHub Actions, pemeriksaan keamanan, build image berversi, deployment eksplisit, rollback kompatibel.
4. Eksperimen gangguan, pengukuran ulang, runbook, postmortem, dan rekaman demo.

## Artefak portofolio dan definisi selesai

- Kode dan konfigurasi yang benar-benar berjalan, dengan petunjuk setup serta perintah build, test, dan demo yang sudah diverifikasi.
- Test deterministik untuk kapasitas, idempotensi, request bersamaan, dan jalur kegagalan terkait.
- Dashboard dan aturan alert yang digunakan saat eksperimen.
- Bukti pipeline normal lulus dan kedua fixture keamanan ditolak.
- Runbook diagnosis dan rollback yang dapat dijalankan ulang tanpa menghapus data.
- Laporan baseline dan eksperimen dengan parameter, hasil aktual, batas lingkungan, dan waktu deteksi/pemulihan.
- Postmortem satu insiden terkontrol: dampak, timeline, penyebab, tindakan pemulihan, dan pencegahan.
- Rekaman demo yang memperlihatkan kegagalan, deteksi, tindakan pemulihan, serta hasil pemeriksaan data.

Implementasi selesai hanya jika seluruh kriteria penerimaan terbukti. Spesifikasi ini tidak menyatakan bahwa aplikasi, repo GitHub, pipeline, atau eksperimen sudah dibuat atau dijalankan.
