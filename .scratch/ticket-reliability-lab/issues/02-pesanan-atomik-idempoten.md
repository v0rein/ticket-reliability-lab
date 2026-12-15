# 02: Pesan Tiket secara atomik dan idempoten

**What to build:** Pengguna dapat membuat dan membaca Pesanan untuk tepat satu Tiket pada satu Acara. Request bersamaan dan retry tidak menyebabkan penjualan melebihi Kapasitas Tiket atau Pesanan ganda.

**Blocked by:** 01: Lihat Acara melalui layanan lokal.

**Status:** ready-for-agent
**Implemented:** `0b466a8`

- [ ] API menyediakan pembuatan Pesanan dan pembacaan Pesanan berdasarkan identitasnya, dengan input dan respons yang terdokumentasi.
- [ ] Validasi menolak input tidak sah dan Acara yang tidak ada tanpa mencatat Pesanan atau mengurangi kapasitas.
- [ ] Kapasitas Tiket, Pesanan, dan hasil idempotensi diperbarui secara atomik; konfirmasi hanya dikirim setelah commit berhasil.
- [ ] Request dengan kunci idempotensi dan isi sama mengembalikan identitas Pesanan yang sama, termasuk setelah restart API.
- [ ] Kunci sama dengan isi berbeda ditolak tanpa mengubah Pesanan atau kapasitas, baik secara berurutan maupun bersamaan.
- [ ] Request bersamaan dengan kunci berbeda yang melebihi kapasitas tidak menghasilkan tiket terjual melebihi kapasitas; penolakan karena kapasitas habis dapat dibedakan dari kegagalan layanan.
- [ ] Request bersamaan dengan kunci sama menghasilkan paling banyak satu Pesanan dan satu pengurangan kapasitas.
- [ ] Jika transaksi sudah berhasil tetapi klien kehilangan respons, retry dengan kunci sama menemukan Pesanan semula. Jika transaksi gagal, tidak ada konfirmasi palsu atau perubahan parsial.
- [ ] PostgreSQL yang tidak tersedia menghasilkan kegagalan terkendali, bukan respons yang menyatakan Pesanan berhasil.
- [ ] Test HTTP dengan PostgreSQL nyata membuktikan seluruh aturan tersebut, termasuk batas kapasitas tepat habis, concurrency, restart, dan respons hilang setelah commit.

## Testing Decisions

Perluas seam HTTP dari tiket 01. Gunakan klien/concurrency dan kendali gangguan pada lingkungan test untuk membuktikan perilaku eksternal. Jangan menambah endpoint produksi khusus untuk membuat test lulus. Data dan kunci setiap test terisolasi; hasil tidak bergantung urutan test atau keberuntungan timing.

## Scope

Tanpa pembayaran, login, pembatalan, atau reservasi sementara. Demonstrasi observability gangguan database berada pada tiket 06; correctness pemesanan harus sudah terbukti di tiket ini.
