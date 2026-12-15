# 05: Deploy dan rollback API tanpa kehilangan Pesanan

**What to build:** Operator dapat memasang image API tertentu dan kembali ke versi baik sebelumnya melalui perintah lokal yang eksplisit, sambil mempertahankan data Pesanan.

**Blocked by:** 04: Validasi perubahan dan hasilkan image rilis.

**Status:** ready-for-agent
**Implemented:** `1ed70c1`

- [ ] Perintah deployment lokal menerima atau memilih identitas image tetap yang lulus CI dan mencatat versi sebelum serta sesudah deployment.
- [ ] Kesiapan API diperiksa setelah deployment; kondisi tidak sehat tidak dilaporkan sebagai deployment sukses.
- [ ] Operator dapat menjalankan rollback eksplisit ke image baik sebelumnya; hasil memperlihatkan versi API yang benar-benar aktif.
- [ ] Rollback hanya mengganti API dan tidak menghapus atau membuat ulang volume PostgreSQL yang berisi data pengguna.
- [ ] Pesanan yang dibuat sebelum pergantian versi tetap dapat dibaca setelah deployment dan setelah rollback; retry kunci lama tidak menggandakan Pesanan.
- [ ] Bukti kompatibilitas mencakup API sebelum dan sesudah rollback dengan skema yang digunakan. Perubahan skema yang memutus kompatibilitas tidak boleh dipasarkan sebagai rollback aman.
- [ ] Identitas image tidak tersedia atau deployment gagal menghasilkan kegagalan yang jelas dan tidak memicu penghapusan data sebagai fallback.
- [ ] Runbook ringkas memuat prasyarat, perintah aktual, pemeriksaan kesiapan/versi/data, serta batas bahwa rollback API bukan pemulihan database.

## Testing Decisions

Amati API melalui HTTP dan jalankan pergantian image nyata pada deployment Compose terisolasi. Bandingkan Pesanan dan perilaku retry sebelum/sesudah; jangan hanya menguji bahwa command mengembalikan exit code nol. Bukti alert rilis rusak tidak diperlukan untuk menyelesaikan tiket ini.

## Scope

Tidak bergantung pada dashboard atau baseline tiket 03. Tidak ada deployment otomatis dari GitHub ke mesin pribadi, rollback database, atau penghapusan volume untuk memulihkan layanan.
