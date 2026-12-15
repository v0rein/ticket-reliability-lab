# Eksperimen rilis rusak terkontrol

Eksperimen ini menjalankan PostgreSQL, API image CI yang baik, Prometheus, dan Alertmanager dalam proyek Compose unik, lalu mengganti hanya API dengan image rusak terkontrol lokal melalui `scripts/deploy.py`. Image rusak hanya memaksa `POST /pesanan` membalas `503 {"detail":"controlled_broken_release"}`; route lain tetap dari image baik. Scope: lokal dan terisolasi di loopback, bukan klaim uptime produksi, rollback data produksi, atau Kubernetes. Jangan memakai eksperimen ini pada endpoint produksi.

Image rusak tidak dipublish ke registry dan bukan contoh secret atau vulnerability: mutasinya hanya route lokal pada image eksperimen. `scripts/deploy.py` menolak image ID lokal di luar proyek `ticket-lab-broken-proof-*` dan tanpa flag eksplisit `--experiment-image`, dan menolak reference GHCR canonical saat flag eksperimen dipakai. Gerbang CI tetap berlaku dan tidak digantikan proof ini: Trivy image scan wajib nihil HIGH/CRITICAL, serta gitleaks workspace scan pada job security CI tetap memeriksa repository. Script proof juga memvalidasi ulang laporan Trivy dan label image sebelum stack dimulai, dan gagal tertutup bila ada temuan HIGH/CRITICAL.

## Prasyarat

Docker Desktop Linux containers harus berjalan dengan context engine lokal; periksa `docker context show` sebelum eksekusi. Gunakan Python 3.13 dan dependency dari lockfile melalui uv. Registry image, image monitoring, dan database memerlukan koneksi saat belum tersedia lokal. Jangan memakai Python `-O` atau `PYTHONOPTIMIZE`: self-check script membutuhkan assertion aktif.

## Membangun image rusak dan memindai

Bangun image rusak lokal dari image baik canonical yang sama dengan default proof:

```sh
docker build -f experiments/Dockerfile.broken \
  --build-arg GOOD_IMAGE=ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450 \
  -t ticket-lab-broken-release:experiment .
BROKEN_ID=$(docker image inspect --format '{{.Id}}' ticket-lab-broken-release:experiment)
docker image inspect --format '{{index .Config.Labels "io.ticket-lab.experiment"}}' "$BROKEN_ID"
```

Label yang diharapkan adalah `broken-release`. Script proof juga memeriksa sendiri label `io.ticket-lab.experiment=broken-release`, source `https://github.com/v0rein/ticket-reliability-lab`, revision 40-hex, kesamaan `Id` dengan `--broken-image`, serta merekam `repoDigests` dan label image baik dan rusak sebelum stack dimulai.

Pindai image dengan Trivy terpin dari CI. Tulis laporan scan di luar repository, misalnya `$TMPDIR/broken-proof`, bukan di `reports/`: metadata image memuat build arg literal seperti `GPG_KEY=...` yang memicu aturan `generic-api-key` pada gitleaks workspace scan. Di Windows, sesuaikan `-v "$PWD/reports:/evidence"` menjadi path absolut host ke folder tujuan di luar repository:

```sh
TRIVY=aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a410d7eb6b70fa71fd9f7f54a36
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD/reports:/evidence" \
  "$TRIVY" --config '' image "$BROKEN_ID" \
  --image-src=docker --scanners=vuln --severity=HIGH,CRITICAL \
  --ignorefile=/dev/null --exit-code=1 \
  --format=json --output=/evidence/broken-image-trivy.json
```

Jangan melanjutkan bila Trivy menemukan HIGH/CRITICAL. Script proof menghitung `Results[].Vulnerabilities[]` dari JSON tersebut, merekam path, sha256 berkas, `ArtifactName` yang harus sama dengan `--broken-image`, jumlah HIGH/CRITICAL, dan total temuan, lalu gagal sebelum operasi Docker bila HIGH atau CRITICAL bukan nol. Gitleaks tetap dijalankan sebagai scan workspace oleh job security CI; proof lokal ini tidak menggantikannya.

## Menjalankan proof

```sh
uv run --frozen python scripts/prove_broken_release.py \
  --broken-image "$BROKEN_ID" \
  --image-scan "$SCAN_DIR/broken-image-trivy.json" \
  --output reports/broken-release.json
```

Script memilih nama proyek `ticket-lab-broken-proof-<uuid>` dan tiga port loopback bebas sendiri. Default `--good-image` adalah digest GHCR canonical di atas. Simpan hasil lama dengan nama lain sebelum menjalankan ulang karena output diganti. Bila target tidak tercapai, pertahankan laporan gagal untuk diagnosis; jangan mengubah target sesudah fault agar hasil menjadi lulus.

## Urutan pengukuran

1. Script memvalidasi laporan Trivy dan label/ID kedua image, memastikan proyek yang dibuat belum memiliki container, lalu memulai PostgreSQL, bootstrap, API, Prometheus, dan Alertmanager dari `compose.database-experiment.yaml`. API tidak memiliki `depends_on` pada compose eksperimen database tersebut.
2. Data khusus dibuat di PostgreSQL lokal: Acara `900008` kapasitas 100000 untuk traffic beban dan Acara `900009` kapasitas 2 untuk pemeriksaan correctness. Pesanan sebelum rilis rusak dibuat pada Acara `900009` dengan kunci `before-broken-release`.
3. Baseline lima detik dijalankan dengan concurrency empat dan harus memenuhi target sehat yang sudah ada: keberhasilan klien minimal 99%, p95 request sukses maksimal 90 ms, kedua operasi teramati, tanpa penolakan bisnis atau respons tak sesuai. Script membekukan target, baseline, hash `monitoring/prometheus/alerts.yaml`, dan hash compose; hash rules harus sama dengan `alert_rules_sha256` pada target.
4. Traffic insiden 25 detik dengan dua worker dimulai, lalu operator menjalankan deploy image rusak melalui helper `scripts/deploy.py` dengan `--experiment-image`. Clock fault dimulai setelah deploy rusak selesai. Selama image rusak aktif, `POST /pesanan` pada Acara `900009` dengan kunci `during-broken-release` harus `503 controlled_broken_release`, `GET /readyz` tetap `200 ready`, dan pesanan sebelum rilis rusak tetap terbaca sama.
5. Script menunggu alert `TicketLabRequestFailures` firing pada Prometheus dan Alertmanager, tercatat per sumber dengan waktu absolut dan `seconds` sejak fault. Metrics selama rusak harus memuat sampel `ticket_lab_http_requests_total` dengan `outcome="server_error"` dan `route="/pesanan"` bernilai lebih dari nol, dan traffic klien insiden harus mencatat `server_error` lebih dari nol.
6. Setelah traffic insiden selesai, operator melakukan rollback eksplisit ke image baik canonical tanpa `--experiment-image`. Journal dan payload kedua deploy disimpan dalam laporan sehingga image ID sebelum dan sesudah dapat diaudit.
7. Setelah rollback, readiness, pesanan sebelum rilis rusak, dan correctness Acara kapasitas dua diperiksa: pesanan lama tetap terbaca dan dapat di-retry dengan kunci semula; kunci `during-broken-release` yang tidak pernah tertulis saat rusak kini membuat pesanan baru, dapat di-replay dan dibaca, serta berbeda dari pesanan sebelumnya; pembelian ketiga dengan kunci baru harus `409 {"detail":"kapasitas_habis"}`.
8. Traffic sehat dua detik dijalankan dan alert harus clear pada kedua API monitoring. Clock pemulihan berhenti di sini, sebelum rekonsiliasi data, sehingga angka pemulihan tidak tercampur durasi audit.
9. Rekonsiliasi dijalankan untuk setiap `uncertain_posts` pada Acara `900008`: retry POST memakai kunci dan body semula, replay harus mengembalikan pesanan yang sama, dan `GET /pesanan/{id}` harus sama. Audit PostgreSQL read-only per batch 500 kunci memastikan tepat satu row dengan ID yang sama per kunci idempotensi, dan perubahan jumlah Pesanan/tiket terjual sama dengan jumlah retry `201`. Proof ini tidak mensyaratkan adanya outcome timeout tertentu dari traffic insiden.
10. Database dibandingkan dengan identitas sebelum fault, lalu traffic pasca-cleanup dua detik harus sehat tanpa alert aktif serta pesanan sebelumnya tetap terbaca/di-retry sama.

Definisi clock dalam laporan:

- `detection_seconds`: nilai minimum `seconds` per sumber pada `detection`, sejak deploy rusak selesai (`fault_started_at`) sampai firing `TicketLabRequestFailures` pertama yang teramati.
- `rollback_seconds`: selisih monotonic `rollback_completed_at` dikurangi `rollback_requested_at`, yaitu durasi perintah deploy image baik.
- `time_to_healthy_from_rollback_seconds`: sejak rollback selesai (`rollback_completed_at`) sampai traffic sehat dan alert clear teramati (`healthy_at`), tanpa waktu rekonsiliasi data.
- `time_to_healthy_from_fault_seconds`: sejak deploy rusak selesai sampai traffic sehat dan alert clear teramati.

Laporan beban memasukkan seluruh percobaan valid dalam denominator, termasuk `server_error`; angka hanya berlaku untuk jendela lokal, beban, dan durasi yang tercatat. Kunci dalam `uncertain_posts` adalah identitas sintetis beban untuk rekonsiliasi, bukan secret atau label metrics.

## Cleanup dan kegagalan

Pada cleanup normal script menghentikan hanya proyek miliknya dengan `dc down` tanpa `-v`, lalu memeriksa named volume database masih dapat di-inspect berdasarkan nama. Laporan menyimpan `containers_stopped: true` dan `volume_deleted: false` beserta daftar volume. Jangan menjalankan `down --volumes`, `volume prune`, menghapus Pesanan, atau membuat ulang database untuk menyamarkan kegagalan.

Bila pemeriksaan gagal saat image rusak masih aktif, cleanup mencoba rollback terbaik ke image baik melalui helper deploy yang sama dan merekam hasilnya pada `cleanup_rollback` di laporan; error cleanup tidak menutupi error utama. Bila proses dihentikan paksa sehingga cleanup tidak sempat berjalan, periksa nama proyek dan port dari laporan yang sudah tersimpan, set `API_IMAGE`, `API_PORT`, `PROMETHEUS_PORT`, dan `ALERTMANAGER_PORT` dari laporan, lalu periksa proyek dan rollback secara eksplisit:

```sh
docker compose -p NAMA_PROYEK_DARI_LAPORAN -f compose.database-experiment.yaml ps -a
uv run --frozen python scripts/deploy.py ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450 --project NAMA_PROYEK_DARI_LAPORAN --port PORT_API_DARI_LAPORAN
docker compose -p NAMA_PROYEK_DARI_LAPORAN -f compose.database-experiment.yaml down
```

Pemulihan atau rollback yang gagal tetap menghasilkan laporan gagal dan exit nonzero. Split ini hanya membuktikan kegagalan terkontrol pada `POST /pesanan` selama jendela lokal; ia tidak membuktikan perilaku semua kegagalan rilis, kehilangan data produksi, atau pemulihan antar lingkungan.
