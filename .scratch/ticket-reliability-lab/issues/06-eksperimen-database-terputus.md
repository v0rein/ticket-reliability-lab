# 06: Pulihkan layanan setelah database terputus

**What to build:** Operator dapat menjalankan eksperimen database terputus, melihat dampak serta alert, dan memulihkan layanan tanpa konfirmasi palsu atau Pesanan ganda setelah retry.

**Blocked by:** 02: Pesan Tiket secara atomik dan idempoten; 03: Ukur dampak pengguna dan tetapkan baseline.

**Status:** ready-for-agent
**Implemented:** `a9e9740`, `c14dde3`

- [ ] Eksperimen terisolasi memiliki prasyarat, traffic uji, langkah putus/pulihkan akses PostgreSQL, serta langkah cleanup yang jelas dan dapat diulang.
- [ ] Selama gangguan, API tidak menyatakan Pesanan berhasil tanpa commit; kegagalan dan perubahan kesiapan dapat diamati dari luar.
- [ ] Metrics, log, dan alert menunjukkan dampak terhadap operasi pengguna. Timestamp gangguan dan alert pertama tercatat tanpa mengubah dashboard atau state aplikasi untuk memalsukan hasil.
- [ ] Setelah koneksi pulih, layanan kembali memenuhi kriteria sehat yang ditetapkan pada baseline tanpa menghapus data.
- [ ] Retry dengan kunci yang sama untuk hasil request yang belum diketahui menghasilkan paling banyak satu Pesanan; kapasitas tidak berkurang dua kali. Pesanan sebelum gangguan masih dapat dibaca.
- [ ] Laporan memuat parameter beban, rasio keberhasilan termasuk timeout/kegagalan koneksi, latency dengan kegagalan terpisah, waktu deteksi, dan waktu pemulihan.
- [ ] Pemeriksaan correctness dan traffic normal kembali lulus setelah cleanup. Jika hasil melanggar target, laporkan kegagalan dan perbaiki penyebab sebelum menyatakan eksperimen lulus.

## Testing Decisions

Gunakan seam HTTP, PostgreSQL nyata, dan observability yang sudah ada. Kendalikan gangguan pada lingkungan uji, bukan melalui endpoint produksi khusus atau mock database. Bedakan kegagalan sebelum commit dengan respons hilang setelah commit yang sudah dibuktikan pada tiket 02.

## Scope

Tidak mencakup kehilangan data permanen, restore backup, atau jaminan high availability PostgreSQL. Hasil berlaku untuk eksperimen lokal yang dicatat.
