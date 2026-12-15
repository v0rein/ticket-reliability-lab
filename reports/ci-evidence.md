# Bukti run CI aktual

Ringkasan run GitHub Actions yang diamati pada 2026-12-15 UTC dari repository publik [v0rein/ticket-reliability-lab](https://github.com/v0rein/ticket-reliability-lab). Workflow: `.github/workflows/ci.yml`. Bukti mentah ada di log/job summary GitHub Actions pada tautan run; halaman ini hanya merangkum status dan penyebab penolakan yang teramati. Tidak ada kredensial nyata yang disimpan di repository atau ringkasan ini.

## Run normal dan gerbang penolakan

| Run | Pemicu / commit | Hasil job | Catatan |
| --- | --- | --- | --- |
| [49467743448](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49467743448) | push `d21bca4e203fd6bba0c7b031576c31b2ccacdea9` (`ci: gate scanned image releases`) | quality success, security success, release success | Image CI A diterbitkan: `ghcr.io/v0rein/ticket-reliability-lab@sha256:632b613d8038a1f6fde2b447b356c5b234e09e625c0b3e93bd85a46df112bb8f` |
| [49470259198](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49470259198) | push `fede5e153e1ed606456fdd9a8be5d296ec36e447` (`docs: wait for image readiness before smoke checks`) | quality success, security success, release success | Run normal lulus terbaru yang dipublikasikan; image CI B: `ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450`, revisi `fede5e15…` |
| [49468170331](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170331) | workflow_dispatch `security_fixture=secret` pada `d21bca4e…` | quality skipped, security failure, release skipped | Penolakan yang dimaksud: langkah `Scan entire workspace for secrets` gagal; Gitleaks melaporkan `leaks found: 1` untuk secret AWS sintetis/nonfungsional yang dibuat saat run. Bukan kegagalan checkout/scanner. |
| [49468170429](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49468170429) | workflow_dispatch `security_fixture=dependency` pada `d21bca4e…` | quality skipped, security failure, release skipped | Penolakan yang dimaksud: secret scan lolos, lalu langkah `Scan workspace library vulnerabilities` keluar `1` karena Trivy menemukan temuan HIGH/CRITICAL pada manifest fixture `Django==2.2.0`. Dependency tidak diinstal/dijalankan dan fixture tidak dibangun menjadi image. |

Kedua run penolakan memakai mode `workflow_dispatch` terpisah; release dilewati karena fixture aktif dan karena job security gagal. Kedua image rilis di atas dihasilkan hanya oleh run push normal di `main` tanpa fixture.

## Scanner, kebijakan, dan batas

- Pin scanner di workflow: Gitleaks `v8.30.1` (`sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f`) dan Trivy `0.77.0` (`sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36`); runner `ubuntu-24.04` standar.
- Kebijakan: setiap secret yang dikenali Gitleaks menggagalkan gerbang; temuan HIGH/CRITICAL pada dependency library atau image runtime menggagalkan gerbang sebelum push; tidak memakai ignore file atau pengecualian menyeluruh. Detail ada di [docs/security-ci.md](../docs/security-ci.md).
- Log dan job summary run memuat status tiap scan, versi scanner, temuan tersanitasi, metadata database Trivy bila tersedia, serta digest/revisi image. Log GitHub Actions memiliki masa retensi penyedia; untuk verifikasi baru, jalankan ulang perintah di `docs/security-ci.md`.
- Ringkasan ini berasal dari `gh run list`/`gh run view` pada 2026-12-15; ia tidak mengklaim hasil untuk commit lokal setelah `fede5e1` yang belum dipush. Lulus scanner bukan jaminan bebas kerentanan atau bukti perilaku fungsional.
