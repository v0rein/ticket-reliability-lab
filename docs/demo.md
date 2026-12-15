# Demo insiden rilis rusak dan rollback

Rekaman terminal: [`docs/demo/broken-release.cast`](demo/broken-release.cast). File ini berformat asciinema v2 (JSONL) dan dibuat dari eksekusi nyata `scripts/prove_broken_release.py` pada 2026-12-15 UTC terhadap proyek Compose terisolasi `ticket-lab-broken-proof-711d1bd84b9d47a2860ab417435ae622`. Laporan run yang direkam adalah [`reports/broken-release.json`](../reports/broken-release.json).

Putar rekaman dengan asciinema (atau unggah/pemutar yang mendukung format cast v2):

```sh
asciinema play docs/demo/broken-release.cast
```

Jika `asciinema` belum terpasang, file JSONL dapat dibaca sebagai rekaman peristiwa terminal beserta timestamp relatif; setiap baris setelah header adalah `[detik, "o", teks]`.

## Yang diperlihatkan rekaman

Rekaman menjalankan satu perintah proof (±183 detik) dan menampilkan progres nyata:

1. Validasi laporan Trivy (`ArtifactName` cocok dengan `--broken-image`) serta label image baik/rusak.
2. Stack terisolasi siap dan baseline healthy 868/868, p95 40,0 ms (target beku p95 ≤ 90 ms).
3. Fault terkontrol aktif: `POST /pesanan` → `503 controlled_broken_release`, `/readyz` tetap `200`, dan Pesanan sebelumnya tetap terbaca.
4. Deteksi: `TicketLabRequestFailures` firing di Prometheus dan active di Alertmanager 1,34 detik setelah deploy rusak selesai.
5. Dampak traffic insiden: 1.966/4.958 sukses, 1.847 `server_error`, 1.145 `connection_error` (semua percobaan masuk denominator).
6. Tindakan pemulihan: rollback eksplisit ke image GHCR baik selesai dalam 6,83 detik.
7. Pemeriksaan data setelah rollback: Pesanan lama/retry `200` identitas sama, kunci baru `201`, kapasitas 2 penuh → pembelian ketiga `409 kapasitas_habis`.
8. Kondisi sehat: traffic recovery 384/384 sukses dalam 3,20 detik setelah rollback selesai, alert resolved di kedua sumber.
9. Rekonsiliasi 2.420 POST tidak pasti: setiap kunci tepat satu baris; Pesanan/terjual 682 → 3.102; database identik dengan sebelum fault.
10. Cleanup menghentikan container proyek tanpa menghapus named volume PostgreSQL (`volume_deleted: false`), lalu exit `0` dengan `success: true`.

## Batas dan kejujuran rekaman

- Kegagalan `503` berasal dari image eksperimen lokal berlabel `io.ticket-lab.experiment=broken-release` yang hanya mengubah route `POST /pesanan`. Itu bukan perilaku image rilis CI atau aplikasi normal. Image rusak tidak dipublikasikan dan wajib dipindai Trivy (0 HIGH/CRITICAL) sebelum dipakai.
- Rekaman adalah eksekusi nyata, bukan animasi/simulasi hasil. Perintah di dalamnya memuat path scan lokal host saat rekaman dibuat; untuk mengulang di mesin lain, bangun image rusak, pindai ke direktori di luar repository, lalu jalankan perintah dengan path scan Anda sesuai [runbook rilis rusak](broken-release.md).
- Semua port hanya loopback dan data berada di proyek Compose unik. Eksperimen bukan klaim uptime produksi; angka hanya berlaku untuk jendela lokal yang tercatat. Penjelasan dampak, timeline, penyebab, pemulihan, dan pencegahan ada di [postmortem](postmortem-broken-release.md).

## Mengulang demo

1. Ikuti prasyarat dan langkah membangun/memindai image rusak di [docs/broken-release.md](broken-release.md).
2. Jalankan proof dengan image ID lokal dan laporan Trivy hasil scan Anda:

   ```sh
   uv run --frozen python scripts/prove_broken_release.py \
     --broken-image "$BROKEN_ID" \
     --image-scan "$SCAN_DIR/broken-image-trivy.json" \
     --output reports/broken-release.json
   ```

3. Simpan laporan lama dengan nama lain sebelum menimpa; hasil gagal tetap dipertahankan untuk diagnosis. Rekaman dapat dibuat dengan merekam terminal saat perintah berjalan.
