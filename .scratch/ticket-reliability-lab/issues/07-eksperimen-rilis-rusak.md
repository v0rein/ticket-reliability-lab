# 07: Deteksi rilis rusak dan buktikan pemulihan lewat rollback

**What to build:** Operator dapat mendemokan rilis API rusak yang berdampak pada pengguna, alert yang mendeteksinya, dan rollback yang memulihkan layanan sambil mempertahankan Pesanan.

**Blocked by:** 03: Ukur dampak pengguna dan tetapkan baseline; 05: Deploy dan rollback API tanpa kehilangan Pesanan.

**Status:** ready-for-agent
**Implemented:** `ce2ba71`, `0102589`

- [ ] Eksperimen memiliki image baik dan image rusak terkontrol yang dapat dibedakan melalui identitas tetap; kerusakan terjadi pada jalur HTTP yang benar-benar diuji.
- [ ] Image rusak hanya digunakan pada lingkungan eksperimen, diberi identitas jelas, dan tidak memerlukan penonaktifan gerbang keamanan atau pemalsuan keberhasilan CI.
- [ ] Traffic berjalan sebelum, selama, dan setelah rilis; kegagalan rilis terlihat pada hasil klien dan metrics, bukan hanya log buatan.
- [ ] Alert aktif berdasarkan aturan yang sudah ditetapkan sebelum eksperimen; waktu mulai gangguan dan alert pertama tercatat.
- [ ] Operator menjalankan rollback eksplisit ke image baik; catat waktu tindakan dimulai/selesai, versi yang aktif, dan waktu layanan kembali memenuhi kriteria sehat.
- [ ] Pesanan sebelum eksperimen tetap tersedia, retry tidak menggandakan Pesanan, dan volume database tidak dihapus.
- [ ] Laporan mencatat parameter beban, dampak request, waktu deteksi, waktu pemulihan, serta hasil terhadap target baseline. Angka tidak diklaim sebelum diukur.
- [ ] Cleanup mengembalikan versi baik dan pemeriksaan normal lulus; langkah eksperimen serta pemulihan dapat diulang dari runbook.

## Testing Decisions

Gunakan traffic HTTP, metrics/alert nyata, dan mekanisme deployment/rollback dari tiket 05 sebagai seam operasional. Jangan sekadar menguji pemanggilan fungsi rollback atau menyuntikkan tampilan dashboard agar terlihat berhasil.

## Scope

Tidak ada klaim uptime produksi, rollback data, atau kebutuhan Kubernetes. Kerusakan aplikasi terkontrol bukan contoh secret atau dependency rentan; kedua gerbang keamanan tetap berlaku.
