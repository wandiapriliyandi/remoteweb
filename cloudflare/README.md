# RemoteWebMonitor Hub (Cloudflare)

Worker + Durable Object `Hub` (satu instance): tiap PC client konek wss
langsung ke `/client?token=<CLIENT_TOKEN>`, HP/admin membuka dashboard dan
`/api/state` + `/api/action` dengan kode akses admin (`X-Web-Token` atau
`?token=`). Aturan situs terlarang dan daftar client disimpan di storage DO. Client tidak mengirim status/aktivitas berkala; arah perintah hub ke client, balasan hanya hasil perintah (update/cleanup). URL_ACTIVITY dari client lama diabaikan hub.

- Alamat: https://remoteweb-hub.wandiapriliyandi.workers.dev
- Token: secret Worker `ADMIN_TOKEN` dan `CLIENT_TOKEN`; salinan lokal di
  `tokens.local.json` (jangan di-commit).
- Deploy ulang: skrip pola di riwayat tugas (PUT multipart worker.js +
  dashboard.js, metadata bindings DO + secret + migrasi sqlite Hub).
  `dashboard.js` dibuat dari `server/web_dashboard.py` supaya tampilan HP
  sama dengan dashboard server lokal.
