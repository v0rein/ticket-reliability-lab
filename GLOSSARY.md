# Pemesanan Tiket

Konteks ini mencakup pemesanan tiket acara dengan kapasitas tetap. Pembayaran dan reservasi sementara berada di luar cakupan.

## Language

**Acara**:
Kegiatan yang menyediakan **Tiket** dengan **Kapasitas Tiket** tetap.
_Avoid_: Event sebagai istilah domain alternatif dalam dokumentasi berbahasa Indonesia.

**Tiket**:
Hak masuk untuk satu **Acara**. Satu **Pesanan** mencakup tepat satu tiket.
_Avoid_: Kursi, karena proyek tidak memodelkan tempat duduk bernomor.

**Kapasitas Tiket**:
Batas jumlah **Tiket** yang dapat dipesan untuk satu **Acara**.
_Avoid_: Kuota pengguna, kapasitas server.

**Pesanan**:
Pemesanan terkonfirmasi untuk tepat satu **Tiket** pada satu **Acara**. Pesanan tidak memiliki tahap pembayaran atau reservasi sementara.
_Avoid_: Pembayaran, reservasi sementara, transaksi sebagai sinonim pesanan.
