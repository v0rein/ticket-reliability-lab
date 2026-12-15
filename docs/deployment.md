# Deploy dan rollback API lokal

Gunakan image CI dengan digest tetap. Rollback menjalankan perintah deployment yang sama dengan digest image baik sebelumnya. Script hanya mengganti service API; operator tetap bertanggung jawab memilih image dan memeriksa kompatibilitas skema.

## Prasyarat dan pilihan image

- Docker Desktop Linux containers, Docker Compose v2, Python 3.13, dan uv yang sudah mendapat patch keamanan sesuai README.
- Jalankan perintah dari root repo menggunakan shell POSIX; di Windows dapat memakai Git Bash. Semua port API dipublikasikan hanya ke loopback.
- Periksa `docker context show` dan `docker context inspect` sebelum menjalankan operasi. Docker CLI mengikuti context aktif; gunakan engine lab lokal, bukan context server lain.
- Ambil digest dan revisi sumber dari job release pada run CI normal yang sukses, sesuai [panduan CI](security-ci.md). Jangan memakai `latest`, tag yang bisa dipindahkan, atau image hasil build lokal.
- Pastikan PostgreSQL dan skema kompatibel dengan kedua image. Script tidak menjalankan migrasi atau bootstrap saat mengganti image.

Dua image berikut sudah lulus CI:

```sh
A=ghcr.io/v0rein/ticket-reliability-lab@sha256:632b613d8038a1f6fde2b447b356c5b234e09e625c0b3e93bd85a46df112bb8f
B=ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450
```

A berasal dari revisi `d21bca4e203fd6bba0c7b031576c31b2ccacdea9`, [run 49467743448](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49467743448). B berasal dari revisi `fede5e153e1ed606456fdd9a8be5d296ec36e447`, [run 49470259198](https://github.com/v0rein/ticket-reliability-lab/actions/runs/49470259198). Keduanya memakai kode API dan skema yang sama. Perbedaan digest/revisi ini cukup untuk mengamati pergantian image, tetapi bukan bukti kompatibilitas migrasi skema baru.

Validasi digest dan label oleh script bukan attestation kriptografis. Pemilik registry dapat menerbitkan image berlabel sama melalui jalur lain; operator harus mencocokkan digest dengan run CI yang benar-benar sukses. Lulus scanner merupakan hasil pada versi/database advisori run tersebut, bukan jaminan keamanan selamanya.

## Menyiapkan lab rilis baru

`compose.release.yaml` terpisah dari stack development dan monitoring. Default proyek adalah `ticket-lab-release`, port 8001, dan named volume PostgreSQL milik proyek tersebut. Jangan memakai nama proyek development untuk proof atau eksperimen gangguan.

Hanya untuk lab baru, siapkan database dan bootstrap secara eksplisit:

```sh
export API_IMAGE="$A"
export API_PORT=8001
docker compose -p ticket-lab-release -f compose.release.yaml up -d --wait postgres
docker compose -p ticket-lab-release -f compose.release.yaml run --rm --no-deps bootstrap
uv run --frozen python scripts/deploy.py "$A"
```

Bootstrap melakukan `init` dan `seed` yang ada di aplikasi. Ini bukan perintah rollback dan bukan izin untuk menjalankan migrasi yang memutus kompatibilitas pada database pengguna.

## Mengganti image dan membaca versi aktual

```sh
uv run --frozen python scripts/deploy.py "$B"
curl --fail http://127.0.0.1:8001/readyz
```

Script menarik image sebelum penggantian, memeriksa referensi registry serta label source/revision, lalu menjalankan Compose hanya untuk `api` dengan `--no-deps --no-build --pull never --wait`. PostgreSQL, bootstrap, dan monitoring tidak dijalankan ulang oleh perintah ini.

Hasil JSON menampilkan image sebelum/sesudah, revisi, status running/health, dan hasil operasi. Catatan start dan hasil tersimpan di `.scratch/ticket-reliability-lab/deployments/PROJECT.jsonl`; jangan menganggap catatan start sebagai deployment sukses. Output progress Docker berada di stderr. Kegagalan pull, validasi, atau readiness menghasilkan exit nonzero.

Untuk proyek atau port lain, berikan keduanya secara konsisten:

```sh
uv run --frozen python scripts/deploy.py "$B" --project ticket-lab-release-demo --port 8015 --wait-timeout 45
```

Database proyek tersebut harus sudah disiapkan menggunakan nama proyek, file Compose, dan port yang sama. Jalankan satu operasi pada satu proyek pada satu waktu.

Periksa container aktual bila operasi gagal atau terputus:

```sh
export API_IMAGE="$B"
docker compose -p ticket-lab-release -f compose.release.yaml ps -a api
docker inspect "$(docker compose -p ticket-lab-release -f compose.release.yaml ps -a -q api)" --format '{{.Config.Image}} {{index .Config.Labels "org.opencontainers.image.revision"}} {{.State.Status}} {{.State.Health.Status}}'
```

Jangan membandingkan `Id` image lokal lintas engine sebagai satu jenis digest: Docker containerd dapat memakai digest manifest, sedangkan Docker klasik memakai digest config. Gunakan referensi registry immutable dan revisi yang diamati pada container.

## Rollback eksplisit dan pemeriksaan Pesanan

Sebelum deploy, simpan identitas Pesanan yang sudah dibuat dan kunci idempotensinya secara lokal. Sesudah mengganti image, baca Pesanan itu dan retry dengan kunci serta isi yang sama. Respons retry harus `200` dan memuat identitas yang sama, bukan `201` atau Pesanan baru. Contoh pemesanan/pembacaan terdapat di README.

Jika A adalah image baik yang diamati sebelumnya:

```sh
uv run --frozen python scripts/deploy.py "$A"
curl --fail http://127.0.0.1:8001/readyz
```

Baca kembali Pesanan lama setelah rollback, termasuk Pesanan yang dibuat ketika B aktif. Periksa hasil JSON dan container, bukan hanya nama variabel `A` atau keberhasilan command. Tidak ada rollback otomatis ketika deployment gagal; versi aktif dapat sudah berubah menjadi kandidat yang tidak sehat.

Jika PostgreSQL berhenti, hidupkan service yang sama secara eksplisit sebelum mengharapkan API sehat:

```sh
export API_IMAGE="$A"
docker compose -p ticket-lab-release -f compose.release.yaml start postgres
docker compose -p ticket-lab-release -f compose.release.yaml up -d --no-recreate --wait postgres
uv run --frozen python scripts/deploy.py "$A"
```

Rollback API tidak memulihkan database, memperbaiki data rusak, atau membalik migrasi. Untuk perubahan skema yang tidak kompatibel, jangan menjanjikan rollback aman. Rancang kompatibilitas dua versi terlebih dahulu dan uji perilakunya pada salinan data terisolasi.

## Proof terisolasi yang dapat diulang

```sh
uv run --frozen python scripts/prove_deployment.py --before-image "$A" --candidate-image "$B" --output reports/deployment-proof.json
```

Self-check membuat proyek Compose unik dan port loopback terpisah, memakai PostgreSQL nyata, dan mengamati Pesanan melalui HTTP. Ia menguji A, deploy B, rollback A, retry pada kapasitas habis, image tidak tersedia/tag mutable, serta readiness gagal saat database dihentikan. Identitas container/volume PostgreSQL dan hash skema dibandingkan sebelum/sesudah.

Proof menghentikan proyek miliknya sendiri di akhir tanpa menghapus volume. Nama volume tersisa dicatat agar operator dapat memeriksanya atau menghapusnya secara sadar setelah tidak diperlukan. Jangan menerapkan `down --volumes`, `volume prune`, atau pembuatan ulang database sebagai fallback pemulihan.

File output merupakan observasi aktual dan dapat diganti saat pengulangan; gunakan nama output lain untuk mempertahankan bukti sebelumnya. Proof ini tidak bergantung pada monitoring, target latency, atau alert tiket 03 dan tidak membuktikan downtime produksi.
