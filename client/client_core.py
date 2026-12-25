"""Engine WebSocket Client & integrasi pemantau browser dengan Auto-Updater."""
import asyncio
import json
import os
import socket
import threading
import time
from typing import Callable, Optional
import websockets

from shared.protocol import (
    APP_VERSION,
    TYPE_REGISTER,
    TYPE_URL_ACTIVITY,
    TYPE_UPDATE_RULES,
    TYPE_FORCE_CLOSE,
    TYPE_PING,
    TYPE_PONG,
    TYPE_UPDATE_AVAILABLE,
    TYPE_UPDATE_PROGRESS,
    TYPE_POWER_ACTION,
    TYPE_CLEANUP_CLIENT,
    TYPE_CLEANUP_RESULT,
    TYPE_BANNER_MESSAGE,
    TYPE_REQUEST_LINKS,
    TYPE_LINKS_RESULT,
    TYPE_REQUEST_HISTORY,
    TYPE_HISTORY_RESULT,
    create_message,
    parse_message,
    is_newer_version
)
from client.browser_watcher import (
    BrowserWatcher,
    close_active_tab,
    close_entire_window,
    find_top_browser_window
)
from client.config import load_client_config, save_client_config, save_machine_config, get_config_file
from client.updater import perform_auto_update, should_skip_update_attempt, mark_update_attempt

class ClientEngine:
    def __init__(self):
        self.config = load_client_config()
        self.client_id = self.config.get("client_id")
        self.client_id_base = self.config.get("client_id_base") or self.client_id
        self.username = self.config.get("username", "")
        self.server_ip = self.config.get("server_ip", "127.0.0.1")
        self.server_port = self.config.get("server_port", 8765)
        self.hostname = socket.gethostname()

        self.watcher = BrowserWatcher(check_interval=0.4)
        self.watcher.update_rules(self.config.get("cached_rules", []))

        self.is_connected = False
        self.is_running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws = None
        self._has_logged_connect = False
        self._is_updating = False

        # Callbacks untuk GUI
        self.on_log: Optional[Callable[[str], None]] = None
        self.on_connection_status: Optional[Callable[[bool], None]] = None
        self.on_activity_detected: Optional[Callable[[str, str, bool], None]] = None
        self.on_banner: Optional[Callable[[str], None]] = None
        self._last_block_banner = {}

    @staticmethod
    def get_local_ip() -> str:
        """Mendapatkan alamat IP lokal PC client ini dalam jaringan WiFi/LAN."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    @staticmethod
    def _safe_print(text: str):
        """Print yang tidak pernah meledak di konsol Windows (cp1252 tidak bisa encode emoji)."""
        try:
            print(text)
        except Exception:
            try:
                print(text.encode("ascii", "replace").decode("ascii"))
            except Exception:
                pass

    def log(self, message: str):
        if self.on_log:
            try:
                self.on_log(message)
            except Exception as e:
                self._safe_print(f"[CLIENT] {message} (UI error: {e})")
        else:
            self._safe_print(f"[CLIENT] {message}")

    @property
    def is_cloud(self) -> bool:
        """True bila terhubung ke hub Cloudflare (wss://)."""
        return (self.server_ip or "").strip().startswith("wss://")

    def server_uri(self) -> str:
        """Alamat koneksi: IP LAN biasa, atau URL wss:// penuh (hub Cloudflare).

        Untuk Cloudflare, kolom alamat diisi URL penuh termasuk token, mis.
        wss://remoteweb-hub.<subdomain>.workers.dev/client?token=...
        Token tidak ditulis ke log.
        """
        target = (self.server_ip or "").strip()
        if target.startswith("ws://") or target.startswith("wss://"):
            return target
        return f"ws://{target}:{self.server_port}"

    def update_server_target(self, ip: str, port: int = 8765):
        """Memperbarui alamat target server (IP LAN atau URL wss:// Cloudflare)."""
        self.server_ip = ip.strip()
        self.server_port = int(port)
        self.config["server_ip"] = self.server_ip
        self.config["server_port"] = self.server_port
        if self.config.get("machine_wide"):
            # Alamat bersama semua user hanya bisa diubah admin.
            if not save_machine_config(self.config):
                self.log("PERINGATAN: alamat server bersama tidak tersimpan (butuh hak admin). "
                         "Perubahan hanya berlaku sesi ini; jalankan Setup Client sebagai admin untuk mengubahnya permanen.")
        save_client_config(self.config)
        self._has_logged_connect = False
        shown = self.server_uri().split("?")[0]
        self.log(f"Alamat server diatur ke {shown}")

    def start(self):
        if self.is_running:
            return
        self.is_running = True

        watcher_thread = threading.Thread(target=self._run_browser_watcher, daemon=True)
        watcher_thread.start()

        net_thread = threading.Thread(target=self._run_network_loop, daemon=True)
        net_thread.start()

        history_thread = threading.Thread(target=self._run_nightly_history, daemon=True)
        history_thread.start()

    def _run_browser_watcher(self):
        """Loop pemantau jendela browser di PC client."""
        last_reported_title = ""
        while self.is_running:
            try:
                res = self.watcher.inspect_once()
                if res:
                    browser_name, title, detected_info, is_blocked, matched_rule = res

                    # Hanya log ke tampilan lokal jika terjadi PEMBLOKIRAN
                    if is_blocked:
                        self.log(f"🚨 Situs terlarang ('{matched_rule}') terdeteksi pada {browser_name} -> TAB DITUTUP!")
                        # Banner otomatis di PC ini, anti-spam per aturan 60 detik.
                        now = time.time()
                        last = self._last_block_banner.get(matched_rule, 0)
                        if self.on_banner and now - last >= 60:
                            self._last_block_banner[matched_rule] = now
                            try:
                                self.on_banner(f"PERINGATAN\nSitus ini diblokir admin: {matched_rule}")
                            except Exception:
                                pass

                    if self.on_activity_detected:
                        self.on_activity_detected(browser_name, title, is_blocked)

                    # History dicatat ke file lokal saja. Nanti malam file
                    # itu di-post ke Cloudflare sekali, kalau ada isinya.
                    if title != last_reported_title or is_blocked:
                        last_reported_title = title
                        self._append_history({
                            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "browser": browser_name,
                            "title": title,
                            "url": detected_info,
                            "blocked": bool(is_blocked),
                            "rule": matched_rule,
                        })

                    # Mode Cloudflare: client TIDAK mengirim status/aktivitas
                    # berkala ke hub, cukup menunggu perintah dari server/HP.
                    # Pemblokiran tetap jalan lokal. Laporan aktivitas hanya
                    # untuk Server Admin LAN.
                    if not self.is_cloud and (title != last_reported_title or is_blocked):
                        last_reported_title = title
                        if self.is_connected and self._ws and self._loop:
                            payload = {
                                "browser": browser_name,
                                "title": title,
                                "url_snippet": detected_info,
                                "is_blocked": is_blocked,
                                "matched_rule": matched_rule,
                                "timestamp": time.strftime("%H:%M:%S")
                            }
                            msg = create_message(TYPE_URL_ACTIVITY, payload)
                            asyncio.run_coroutine_threadsafe(self._ws.send(msg), self._loop)
            except Exception:
                pass
            time.sleep(self.watcher.check_interval)

    # -- History lokal, di-post sekali malam ---------------------------
    def _history_path(self) -> str:
        return os.path.join(os.path.dirname(get_config_file()), "history.jsonl")

    def _append_history(self, entry: dict):
        try:
            # Deduplikasi di sumber: kejadian sama (judul+alamat) dalam
            # 10 detik terakhir tidak dicatat dua kali.
            path = self._history_path()
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lines = f.readlines()[-5:]
                for line in reversed(lines):
                    try:
                        prev = json.loads(line)
                    except Exception:
                        continue
                    if prev.get("title") == entry.get("title") and prev.get("url") == entry.get("url"):
                        try:
                            t_prev = time.mktime(time.strptime(prev.get("time", ""), "%Y-%m-%d %H:%M:%S"))
                            t_now = time.mktime(time.strptime(entry.get("time", ""), "%Y-%m-%d %H:%M:%S"))
                            if abs(t_now - t_prev) <= 10:
                                return
                        except Exception:
                            return
                    break
            except FileNotFoundError:
                pass
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _history_post_url(self) -> str:
        """URL post history dari alamat hub wss://.../client?token=..."""
        uri = self.server_uri()
        if not uri.startswith("wss://"):
            return ""
        base, _, query = uri[6:].partition("?")
        host = base.split("/")[0]
        from urllib.parse import quote
        return (f"https://{host}/history?{query}&client_id={quote(str(self.client_id))}"
                f"&hostname={quote(str(self.hostname))}&username={quote(str(self.username))}")

    def post_history_if_any(self) -> bool:
        """Post file history ke Cloudflare sekali; kosong = tidak kirim apa-apa."""
        url = self._history_post_url()
        path = self._history_path()
        if not url or not os.path.exists(path) or os.path.getsize(path) == 0:
            return False
        try:
            import urllib.request
            body = open(path, "rb").read()
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "Content-Type": "application/x-ndjson",
                "User-Agent": "Mozilla/5.0 RemoteWebMonitorClient",
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status != 200:
                    return False
            os.remove(path)
            self.log("🌙 History hari ini terkirim ke Cloudflare.")
            return True
        except Exception as e:
            self.log(f"History belum terkirim ({e}), dicoba lagi malam berikutnya.")
            return False

    def _run_nightly_history(self):
        """Sekali malam (23.00 waktu PC) post history kalau ada isinya.

        Pengecekan jam ini lokal saja, bukan kiriman jaringan berkala.
        """
        last_post_date = ""
        while self.is_running:
            now = time.localtime()
            today = time.strftime("%Y-%m-%d", now)
            if now.tm_hour >= 23 and last_post_date != today:
                if self.post_history_if_any():
                    last_post_date = today
                elif not os.path.exists(self._history_path()) or os.path.getsize(self._history_path()) == 0:
                    last_post_date = today  # kosong, tidak ada yang dikirim
            time.sleep(60)

    def _run_network_loop(self):
        """Event loop asyncio untuk koneksi WebSocket ke server."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_loop())

    async def _connect_loop(self):
        was_connected = False
        while self.is_running:
            uri = self.server_uri()
            try:
                async with websockets.connect(uri, ping_interval=None) as ws:  # tanpa heartbeat/keepalive
                    self._ws = ws
                    self.is_connected = True
                    was_connected = True

                    # Hanya log sekali saat status berubah menjadi terhubung
                    if not self._has_logged_connect:
                        self.log("✅ Berhasil terhubung ke server (LAN/Cloudflare).")
                        self._has_logged_connect = True

                    if self.on_connection_status:
                        self.on_connection_status(True)

                    # Registrasi ke server dengan menyertakan versi
                    reg_msg = create_message(TYPE_REGISTER, {
                        "client_id": self.client_id,
                        "base_client_id": self.client_id_base,
                        "username": self.username,
                        "hostname": self.hostname,
                        "ip": self.get_local_ip(),
                        "rules_count": len(self.watcher.blocked_keywords),
                        "version": APP_VERSION
                    })
                    await ws.send(reg_msg)

                    # Dengarkan pesan dari server
                    async for raw_msg in ws:
                        msg = parse_message(raw_msg)
                        mtype = msg.get("type")
                        payload = msg.get("payload", {})

                        if mtype == TYPE_UPDATE_RULES:
                            new_rules = payload.get("rules", [])
                            self.watcher.update_rules(new_rules)
                            self.config["cached_rules"] = new_rules
                            save_client_config(self.config)
                            self.log(f"📥 Aturan diperbarui oleh Admin ({len(new_rules)} situs/kata kunci).")

                        elif mtype == TYPE_FORCE_CLOSE:
                            mode = payload.get("mode", "tab")
                            hwnd, btitle, bname = find_top_browser_window()
                            if hwnd:
                                if mode == "window":
                                    close_entire_window(hwnd)
                                    self.log(f"🛑 Menutup jendela browser {bname} atas perintah Admin.")
                                else:
                                    close_active_tab(hwnd)
                                    self.log(f"🛑 Menutup tab browser {bname} atas perintah Admin.")

                        elif mtype == TYPE_UPDATE_AVAILABLE:
                            target_ver = payload.get("version", "")
                            download_url = payload.get("download_url", "")
                            changelog = payload.get("changelog", "")
                            expected_sha256 = payload.get("sha256", "")
                            github_url = payload.get("github_url", "")
                            self.log(f"🔔 Server menawarkan update versi v{target_ver}: {changelog}")

                            if not self._is_updating and is_newer_version(target_ver, APP_VERSION):
                                if should_skip_update_attempt(self.config, target_ver):
                                    # Versi sama baru saja dicoba tapi versi tidak naik: file dari
                                    # server kemungkinan salah versi. Berhenti, jangan berputar.
                                    detail = (
                                        f"Update v{target_ver} sudah dicoba tetapi versi aplikasi tidak naik "
                                        "(tetap v" + APP_VERSION + ") - file update dari server kemungkinan "
                                        "salah versi. Percobaan diabaikan agar tidak berputar (loop)."
                                    )
                                    self.log(f"⚠️ {detail}")
                                    if self.is_connected and self._ws and self._loop:
                                        msg = create_message(TYPE_UPDATE_PROGRESS, {
                                            "client_id": self.client_id,
                                            "status": "failed",
                                            "percent": 0,
                                            "version": target_ver,
                                            "detail": detail
                                        })
                                        asyncio.run_coroutine_threadsafe(self._ws.send(msg), self._loop)
                                else:
                                    mark_update_attempt(self.config, target_ver)
                                    try:
                                        save_client_config(self.config)
                                    except Exception:
                                        pass
                                    self._is_updating = True
                                    sumber = "GitHub (perintah server)" if github_url else "Server (LAN)"
                                    self.log(f"🚀 Memulai unduhan otomatis v{target_ver} dari {sumber}...")
                                    threading.Thread(
                                        target=self._execute_auto_update,
                                        args=(download_url, target_ver, expected_sha256, github_url),
                                        daemon=True
                                    ).start()
                            else:
                                self.log(f"Aplikasi sudah pada versi terbaru (v{APP_VERSION}).")

                        elif mtype == TYPE_CLEANUP_CLIENT:
                            self.log("🧹 Server meminta pembersihan folder sisa (_MEI & file update temp)...")
                            threading.Thread(target=self._execute_cleanup, daemon=True).start()

                        elif mtype == TYPE_BANNER_MESSAGE:
                            text = str(payload.get("text") or "").strip()[:500]
                            if text:
                                self.log(f"📣 Pesan banner dari Admin: {text}")
                                if self.on_banner:
                                    try:
                                        self.on_banner(text)
                                    except Exception:
                                        pass

                        elif mtype == TYPE_REQUEST_LINKS:
                            # Balasan sekali atas permintaan HP, bukan kiriman berkala.
                            current = None
                            try:
                                res = self.watcher.inspect_once()
                                if res:
                                    bname, title, detected, blocked, rule = res
                                    url = detected[5:] if detected.startswith("URL: ") else ""
                                    current = {"browser": bname, "title": title, "url": url, "blocked": bool(blocked)}
                            except Exception:
                                pass
                            recent = []
                            try:
                                hpath = self._history_path()
                                if os.path.exists(hpath):
                                    with open(hpath, "r", encoding="utf-8") as f:
                                        lines = f.readlines()[-10:]
                                    seen_keys = set()
                                    for line in reversed(lines):
                                        try:
                                            e = json.loads(line)
                                            url = str(e.get("url") or "")
                                            if url.startswith("URL: "):
                                                url = url[5:]
                                            if " " in url or "." not in url:
                                                url = ""
                                            key = (e.get("title",""), url)
                                            if key in seen_keys:
                                                continue
                                            seen_keys.add(key)
                                            recent.append({"time": e.get("time",""), "browser": e.get("browser",""),
                                                           "title": e.get("title",""), "url": url,
                                                           "blocked": bool(e.get("blocked"))})
                                        except Exception:
                                            pass
                            except Exception:
                                pass
                            reply = create_message(TYPE_LINKS_RESULT, {
                                "client_id": self.client_id, "current": current, "recent": recent})
                            await ws.send(reply)
                            self.log("🔗 Link yang dibuka dikirim atas permintaan Admin.")

                        elif mtype == TYPE_REQUEST_HISTORY:
                            entries = []
                            try:
                                hpath = self._history_path()
                                if os.path.exists(hpath):
                                    with open(hpath, "r", encoding="utf-8") as f:
                                        lines = f.readlines()[-100:]
                                    for line in lines:
                                        try:
                                            e = json.loads(line)
                                            entries.append({
                                                "time": e.get("time", ""), "browser": e.get("browser", ""),
                                                "title": e.get("title", ""), "url": e.get("url", ""),
                                                "blocked": bool(e.get("blocked")), "rule": e.get("rule", "")})
                                        except Exception:
                                            pass
                            except Exception:
                                pass
                            await ws.send(create_message(TYPE_HISTORY_RESULT, {
                                "client_id": self.client_id, "hostname": self.hostname,
                                "entries": entries}))
                            self.log(f"🕘 Riwayat terakhir ({len(entries)} entri) ditarik Admin.")

                        elif mtype == TYPE_POWER_ACTION:
                            action = payload.get("action", "").lower()
                            delay = int(payload.get("delay", 5))
                            reason = payload.get("message", "Perintah dari Server Admin")
                            self._handle_power_action(action, delay, reason)


            except (websockets.exceptions.ConnectionClosed, OSError, Exception):
                self.is_connected = False
                self._ws = None

                # Catat putus koneksi HANYA jika sebelumnya pernah terhubung
                if was_connected:
                    self.log("⚠️ Koneksi ke server terputus. Mencoba menghubungkan kembali...")
                    was_connected = False
                    self._has_logged_connect = False

                if self.on_connection_status:
                    self.on_connection_status(False)

            # Hanya bila koneksi putus: coba sambung lagi sesudah jeda.
            # Saat terhubung tidak ada cek/heartbeat berkala sama sekali.
            time.sleep(30)

    def _execute_cleanup(self):
        """Membersihkan folder sisa _MEI & file unduhan update di Temp, lalu lapor hasilnya ke server."""
        from client.updater import cleanup_leftover_folders
        try:
            res = cleanup_leftover_folders()
        except Exception as e:
            res = {"mei_deleted": 0, "mei_failed": 0, "files_deleted": 0, "error": str(e)}
        self.log(
            f"🧹 Pembersihan selesai: {res.get('mei_deleted', 0)} folder _MEI + "
            f"{res.get('files_deleted', 0)} file sisa terhapus"
            + (f", {res.get('mei_failed', 0)} folder gagal (sedang dipakai)." if res.get("mei_failed") else ".")
        )
        if self.is_connected and self._ws and self._loop:
            msg = create_message(TYPE_CLEANUP_RESULT, {"client_id": self.client_id, **res})
            asyncio.run_coroutine_threadsafe(self._ws.send(msg), self._loop)

    def _execute_auto_update(self, download_url: str, target_ver: str, expected_sha256: str = "", github_url: str = ""):
        """Menjalankan proses auto-update di thread terpisah dan melaporkan progres ke Server."""
        def _on_status(status: str, percent: int, detail: str = ""):
            if status == "downloading":
                self.log(f"📥 Mengunduh update: {percent}%")
            elif status == "installing":
                self.log("⚙️ Mengganti file program dan merestart client...")
            elif status == "failed":
                self.log(f"❌ Gagal memperbarui aplikasi dari server. Penyebab: {detail or 'tidak diketahui'}")
                self._is_updating = False

            # Laporkan ke Server Admin via WebSocket jika koneksi aktif
            if self.is_connected and self._ws and self._loop:
                msg = create_message(TYPE_UPDATE_PROGRESS, {
                    "client_id": self.client_id,
                    "status": status,
                    "percent": percent,
                    "version": target_ver,
                    "detail": detail
                })
                asyncio.run_coroutine_threadsafe(self._ws.send(msg), self._loop)

        perform_auto_update(download_url, _on_status, version=target_ver, expected_sha256=expected_sha256, github_url=github_url)

    def _handle_power_action(self, action: str, delay: int = 5, reason: str = ""):
        """Mengeksekusi perintah shutdown, restart, atau cancel pada PC Client."""
        import subprocess
        delay = max(0, min(delay, 300))  # Batasi jeda 0 - 300 detik
        reason_msg = reason or ("Perintah dari Server Admin" if action != "cancel" else "Dibatalkan oleh Server Admin")

        try:
            if action == "shutdown":
                self.log(f"⚡ Menerima perintah SHUTDOWN dari Server Admin (Jeda: {delay}s)...")
                # /s = shutdown, /f = force close apps, /t = delay detik, /c = pesan
                cmd = ["shutdown", "/s", "/f", "/t", str(delay), "/c", reason_msg]
                subprocess.run(cmd, check=False, creationflags=0x08000000)
            elif action == "restart":
                self.log(f"🔄 Menerima perintah RESTART dari Server Admin (Jeda: {delay}s)...")
                # /r = restart, /f = force close apps, /t = delay detik, /c = pesan
                cmd = ["shutdown", "/r", "/f", "/t", str(delay), "/c", reason_msg]
                subprocess.run(cmd, check=False, creationflags=0x08000000)
            elif action == "cancel":
                self.log("🛡️ Menerima perintah PEMBATALAN shutdown/restart dari Server Admin...")
                cmd = ["shutdown", "/a"]
                subprocess.run(cmd, check=False, creationflags=0x08000000)
        except Exception as e:
            self.log(f"❌ Gagal menjalankan perintah daya ({action}): {e}")

    def stop(self):
        self.is_running = False
