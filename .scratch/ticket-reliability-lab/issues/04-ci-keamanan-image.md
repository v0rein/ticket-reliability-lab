# 04: Validasi perubahan dan hasilkan image rilis

**What to build:** Maintainer memperoleh hasil CI yang dapat dipercaya: perubahan normal diuji dan menghasilkan image API yang dapat diambil untuk deployment lokal; perubahan tidak aman ditolak dengan alasan yang terlihat.

**Blocked by:** 02: Pesan Tiket secara atomik dan idempoten.

**Status:** ready-for-agent
**Implemented:** `d21bca4`, `fede5e1`

- [ ] Repository GitHub milik pengguna terhubung dan GitHub Actions menjalankan test perilaku aplikasi dengan PostgreSQL terisolasi, pemeriksaan keamanan, dan build image. Periksa akses serta batas akun sebelum memakai layanan berbayar; jangan mengasumsikan remote atau kredensial sudah ada.
- [ ] Kebijakan secret dan dependency rentan memiliki kriteria penolakan eksplisit; pipeline normal lulus tanpa mengabaikan temuan secara menyeluruh.
- [ ] Dua eksperimen terisolasi membuktikan fixture secret palsu yang dikenali scanner dan dependency rentan masing-masing ditolak pemeriksaan terkait. Temuan terlihat pada output; jangan mengecualikan fixture dari pemindaian.
- [ ] Fixture tidak memakai kredensial nyata dan image eksperimen rentan tidak dipublikasikan sebagai rilis normal.
- [ ] Image yang dinyatakan layak deployment hanya diterbitkan setelah gerbang wajib lulus; tersedia identitas tetap yang dapat dipetakan ke revisi sumber, bukan hanya latest.
- [ ] Cara mengambil image yang lulus CI untuk deployment lokal didokumentasikan dan diverifikasi. Image yang diambil sesuai identitas hasil CI.
- [ ] Workflow kontribusi tidak tepercaya tidak mendapat secret atau izin publikasi/deployment; tidak ada self-hosted runner yang menerima kode PR eksternal.
- [ ] Versi scanner, kebijakan, dan versi database kerentanan bila tersedia dicatat pada bukti eksperimen sehingga hasil yang berubah dapat dijelaskan.

## Testing Decisions

Selain test HTTP yang sudah tersedia, seam tiket ini adalah hasil workflow dan image yang dihasilkan. Tunjukkan satu run normal lulus serta dua run terpisah yang ditolak karena alasan yang dimaksud, bukan karena workflow salah konfigurasi. Hindari test yang sekadar mencari teks di konfigurasi CI.

## Scope

Kode berada di GitHub, tetapi issue tetap Markdown lokal. Deployment ke mesin pengguna bukan tindakan otomatis GitHub Actions. Registry dan izin dipilih seminimal mungkin agar pengambilan image benar-benar bekerja tanpa biaya wajib.
