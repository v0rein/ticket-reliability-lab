# 01: Lihat Acara melalui layanan lokal

**What to build:** Pengguna dapat menjalankan Ticket Reliability Lab secara lokal dan melihat Acara beserta Kapasitas Tiket melalui HTTP. Ini jalur pertama yang utuh dari layanan hingga data tersimpan, bukan tiket setup infrastruktur saja.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent
**Implemented:** `98761e3`

- [ ] Python, FastAPI, dan PostgreSQL berjalan melalui Docker Compose dengan konfigurasi lokal yang terdokumentasi dan tanpa biaya cloud wajib.
- [ ] Data Acara contoh dengan Kapasitas Tiket tetap tersedia melalui API. Data contoh dapat disiapkan ulang tanpa menggandakan Acara secara tidak sengaja.
- [ ] Pemeriksaan kesiapan layanan berhasil hanya ketika API dapat melayani kebutuhan database; database tidak tersedia menghasilkan kondisi tidak siap, bukan sukses palsu.
- [ ] Acara tetap tersimpan setelah restart layanan tanpa menghapus volume database.
- [ ] Test melalui HTTP dengan PostgreSQL nyata dan terisolasi membuktikan daftar Acara, kondisi data kosong, serta kesiapan ketika database tersedia dan tidak tersedia.
- [ ] Petunjuk setup, menjalankan, menghentikan, dan memverifikasi layanan menggunakan perintah yang benar-benar sudah dicoba; tindakan yang menghapus data diberi peringatan eksplisit.

## Testing Decisions

Gunakan HTTP sebagai seam utama, dengan database nyata yang tidak menyentuh data pengguna. Belum ada prior art test dalam repo. Assert respons dan data yang terlihat pengguna, bukan struktur fungsi, urutan pemanggilan helper, atau teks sumber.

## Scope

Ikuti spesifikasi Ticket Reliability Lab dan vocabulary glossary. Pemesanan, observability lengkap, CI, dan rollback ditangani tiket berikutnya; tidak perlu prefactoring karena belum ada aplikasi.
