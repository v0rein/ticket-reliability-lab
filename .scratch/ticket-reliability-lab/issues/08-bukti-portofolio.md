# 08: Terbitkan bukti portofolio yang dapat diulang

**What to build:** Reviewer portofolio dapat menjalankan layanan, memeriksa bukti CI, dan mengikuti demo insiden sampai pemulihan, dengan klaim yang sesuai hasil nyata dan batas lingkungan lokal.

**Blocked by:** 04: Validasi perubahan dan hasilkan image rilis; 06: Pulihkan layanan setelah database terputus; 07: Deteksi rilis rusak dan buktikan pemulihan lewat rollback.

**Status:** ready-for-agent
**Implemented:** `b1cf98f`

- [ ] Panduan menjelaskan tujuan proyek, arsitektur/aliran data, prasyarat dan versi tooling, setup, build, test, serta demo menggunakan perintah yang benar-benar diverifikasi.
- [ ] Reviewer dapat mengakses bukti CI normal lulus serta penolakan fixture secret palsu dan dependency rentan secara terpisah; tidak ada kredensial nyata pada artefak yang diterbitkan.
- [ ] Dashboard dan aturan alert yang diterbitkan sama dengan yang digunakan dalam eksperimen, bukan contoh yang belum dijalankan.
- [ ] Laporan baseline dan eksperimen memuat lingkungan, parameter, target yang ditetapkan sebelumnya, hasil aktual, dampak pengguna, waktu deteksi/pemulihan, serta batas interpretasi.
- [ ] Runbook diagnosis dan rollback dapat diikuti dari keadaan awal yang didokumentasikan, memeriksa versi serta data, dan tidak menghapus volume PostgreSQL.
- [ ] Satu postmortem insiden terkontrol mencatat dampak, timeline, penyebab, pemulihan, dan pencegahan berdasarkan bukti, tanpa menyamarkan hasil yang gagal.
- [ ] Rekaman demo memperlihatkan kegagalan, deteksi, tindakan pemulihan, kondisi sehat, dan pemeriksaan Pesanan; tidak menyajikan footage rekayasa sebagai perilaku aplikasi.
- [ ] Dari lingkungan lokal terisolasi, jalankan ulang alur setup dan smoke demo menggunakan panduan akhir; catat perintah serta hasilnya. Verifikasi correctness terkait kapasitas dan idempotensi tetap lulus setelah eksperimen.
- [ ] Petunjuk repository untuk AI assistant diperbarui agar mencerminkan aplikasi dan perintah yang sudah benar-benar ada, tanpa mempertahankan klaim workspace kosong.
- [ ] Artefak menyatakan eksperimen lokal, bukan uptime produksi atau proyeksi SLO bulanan. Biaya dan batas layanan eksternal dijelaskan jika relevan.

## Testing Decisions

Validasi pada permukaan tertinggi: reviewer mengikuti panduan dan menjalankan layanan, test HTTP, serta demo operasional. Periksa tautan bukti yang nyata; jangan menganggap keberadaan dokumen atau panjang rekaman membuktikan sistem bekerja. Gunakan hasil tiket sebelumnya, bukan membuat ulang arsitektur test.

## Scope

Tidak menambah fitur aplikasi atau membuat klaim produksi. Jangan menutup gap bukti dengan screenshot palsu, hasil yang diperkirakan, atau angka performa tanpa pengukuran.
