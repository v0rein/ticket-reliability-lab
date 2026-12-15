# CI keamanan dan image rilis

Repository publik: [v0rein/ticket-reliability-lab](https://github.com/v0rein/ticket-reliability-lab). Workflow dan job summary: [CI](https://github.com/v0rein/ticket-reliability-lab/actions/workflows/ci.yml). Issue tetap Markdown lokal.

## Gerbang dan izin

Workflow berjalan pada push ke main, pull request, dan workflow_dispatch. Job quality dan security memakai runner GitHub-hosted Ubuntu 24.04 standar dengan token contents:read. Checkout tidak menyimpan kredensial Git. Test memakai PostgreSQL terisolasi melalui Compose; typecheck, lint, dan seluruh test perilaku harus lulus.

Job release membutuhkan kedua gerbang tersebut sukses dan hanya berjalan pada main milik repository ini, bukan event pull_request, serta tanpa fixture eksperimen. Hanya job itu memperoleh packages:write. Image runtime yang benar-benar akan diterbitkan dipindai lagi sebelum login registry atau push. Tidak ada self-hosted runner, pull_request_target, deployment ke laptop, atau personal access token tambahan.

Checkout dipatok ke commit action; Gitleaks dan Trivy dipatok ke versi serta digest container dalam `.github/workflows/ci.yml`. File workflow adalah sumber kebenaran pin dan perintah scanner.

## Kebijakan penolakan

- Gitleaks: setiap temuan secret yang dikenali scanner menggagalkan gerbang. Seluruh riwayat Git dan workspace diperiksa. Komentar inline allow dan file ignore tidak dipakai untuk melewati temuan.
- Trivy filesystem: temuan HIGH/CRITICAL pada dependency library menggagalkan gerbang.
- Trivy image: temuan HIGH/CRITICAL pada paket OS maupun library menggagalkan penerbitan.
- Tidak memakai ignore-unfixed atau pengecualian menyeluruh. Konfigurasi Trivy dari repository dan file ignore dinonaktifkan untuk gerbang ini.

Temuan severity lain tidak menjadi gerbang HIGH/CRITICAL. Lulus scanner bukan jaminan tidak ada secret, kerentanan baru, atau bug aplikasi. Jika temuan baru muncul karena database advisori berubah, perbaiki penyebabnya; jangan mengubah policy agar run terlihat hijau.

Runtime memakai Python 3.13 Alpine yang dipatok digest dan diperbarui paket OS-nya saat build. Builder/test memakai uv 0.13.15; hasil instalasi dependency disalin ke runtime tanpa uv, pip, cache build, source test, atau fixture. Pemisahan ini mengurangi komponen yang harus dipindai, bukan menyembunyikan temuan melalui ignore. Base image tetap perlu diperbarui bila scanner menemukan kerentanan baru.

## Dua eksperimen penolakan terisolasi

```sh
gh workflow run ci.yml --ref main -f security_fixture=secret
gh workflow run ci.yml --ref main -f security_fixture=dependency
gh run list --workflow ci.yml --limit 10
```

Jalankan sebagai dua run terpisah. Mode secret membuat nilai access-key AWS palsu/nonfungsional dari potongan string saat run berlangsung. Mode dependency membuat manifest `Django==2.2.0` untuk dipindai; dependency tersebut tidak diinstal atau dijalankan. Fixture tidak disimpan sebagai secret nyata, tidak dikecualikan dari pemindaian, dan tidak dibangun menjadi image rilis.

Pada kedua mode, quality dilewati karena perubahan hanya fixture scanner; release tetap tidak memenuhi syarat. Hasil yang benar adalah workflow gagal pada scanner yang dimaksud, bukan karena checkout, download database, atau konfigurasi salah. Run secret harus gagal pada pemeriksaan workspace; run dependency harus melewati secret scan lalu gagal pada pemeriksaan dependency.

Gunakan ID run dari daftar untuk menunggu dan membaca penyebab:

```sh
gh run watch RUN_ID --exit-status
gh run view RUN_ID --log-failed
```

Ganti RUN_ID dengan angka run yang ingin diperiksa. Exit nonzero untuk eksperimen penolakan memang diharapkan; itu bukan alasan mengabaikan kegagalan run normal.

## Bukti run aktual

Ringkasan yang diamati pada 2026-12-15 UTC beserta tautan dan penyebab penolakan ada di [reports/ci-evidence.md](../reports/ci-evidence.md). Run normal lulus terbaru: [49470259198](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49470259198) (quality/security/release sukses, image digest `84abb90f…6f450`, revisi `fede5e15…`). Dua run `workflow_dispatch` terpisah ditolak oleh pemeriksaan yang dimaksud: [49468170331](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170331) (`security_fixture=secret`, Gitleaks `leaks found: 1`) dan [49468170429](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170429) (`security_fixture=dependency`, Trivy keluar `1` untuk `Django==2.2.0`); keduanya melewati quality, gagal di security, dan tidak menjalankan release. Log/summary mentah ada pada run GitHub Actions; ringkasan repo ini tidak menggantikan `gh run view` untuk run baru.

## Bukti dan perubahan database advisori

Log dan job summary merekam commit, jenis fixture, status tiap gerbang, versi scanner, temuan yang disanitasi, dan metadata database Trivy bila scanner sudah mengunduhnya. Secret/Match mentah tidak dicetak dalam ringkasan. Jika suatu tahap tidak berjalan, summary menyatakannya, bukan mengklaim scanner lulus.

Run normal juga mencatat ID image lokal, label revisi sumber, dan referensi registry lengkap dengan digest setelah push. Run eksperimen tidak menerbitkan image. Bukti disimpan di log/job summary GitHub; tidak ada upload artifact atau konfigurasi cache berbayar.

## Visibilitas dan biaya

[Runner standar pada repository publik gratis](https://docs.github.com/en/billing/concepts/product-billing/github-actions). [Penyimpanan dan bandwidth Container registry saat ini gratis](https://docs.github.com/en/billing/concepts/product-billing/github-packages); kebijakan penyedia dapat berubah. Workflow tidak memilih larger runner, menambah anggaran, atau mengaktifkan layanan berbayar.

Visibilitas package GHCR tidak otomatis mengikuti repository. Pada penerbitan pertama, pemilik perlu membuka package di GitHub, memilih Package settings, lalu Danger Zone, Change visibility, Public. Pengguna telah menyetujui image publik; perubahan ini tidak dapat dikembalikan menjadi privat menurut GitHub. Sampai package menjadi publik, pull anonim dapat ditolak meskipun workflow berhasil. Jangan menyebut pull terverifikasi sebelum benar-benar berhasil.

## Mengambil image yang sudah lulus CI

1. Buka run normal yang sukses dan job summary release. Salin referensi lengkap `ghcr.io/v0rein/ticket-reliability-lab@sha256:...` serta full commit SHA dari run yang sama.
2. Isi IMAGE dengan referensi tersebut, bukan contoh yang belum diisi, tag latest, atau hasil build lokal. Lalu jalankan:

   ```sh
   docker pull "$IMAGE"
   docker image inspect "$IMAGE" --format '{{json .RepoDigests}}'
   docker image inspect "$IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'
   ```

3. Pastikan digest cocok dengan summary dan label revision cocok dengan full commit SHA run itu. Tag `sha-COMMIT` membantu pencarian tetapi digest adalah identitas image yang dipakai untuk deployment; tag dapat dipindahkan oleh pihak yang memiliki izin registry.
4. Untuk smoke lokal tanpa mengganti layanan development, pastikan PostgreSQL lab sudah siap dan port 8001 tersedia. Hanya readiness saat startup yang memakai retry terbatas; kegagalan tetap menghasilkan status nonzero dan container dibersihkan:

   ```sh
   docker run --detach --rm --name ticket-lab-ci-image --network ticket-lab_default -e DATABASE_URL=postgresql://ticket_lab:ticket_lab_local_only@postgres:5432/ticket_lab -p 127.0.0.1:8001:8000 "$IMAGE" &&
   (
     status=0
     curl --fail --retry 10 --retry-all-errors --retry-delay 1 --retry-max-time 15 --connect-timeout 1 --max-time 2 http://127.0.0.1:8001/readyz &&
       curl --fail --connect-timeout 1 --max-time 2 http://127.0.0.1:8001/acara || status=$?
     docker stop ticket-lab-ci-image &&
       exit "$status"
   )
   ```

Kredensial contoh hanya milik lab lokal. Smoke membaca data yang sudah ada tanpa menghapus volume atau melakukan deployment otomatis dari GitHub. Kesesuaian label sumber bukan attestation atau tanda tangan kriptografis; keduanya tidak diklaim oleh tiket ini.
