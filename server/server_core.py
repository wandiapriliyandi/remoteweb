"""WebSocket Server Engine untuk PC Server Admin dengan Layanan Auto-Update Lokal."""
import asyncio
import hashlib
import ipaddress
import secrets
import http.server
import json
import os
import socket
import sys
import threading
import time
from typing import Callable, Dict, List, Optional
import websockets
from websockets.server import WebSocketServerProtocol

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
    create_message,
    parse_message
)

try:
    from server.history_db import add_history_entry
    from server.web_dashboard import DASHBOARD_HTML
    from server.storage import save_blocked_domains, get_config_file
except (ImportError, ModuleNotFoundError):
    from history_db import add_history_entry
    from web_dashboard import DASHBOARD_HTML
    from storage import save_blocked_domains, get_config_file

class ClientSession:
    """Menyimpan data sesi dan aktivitas live dari PC Client."""
    def __init__(self, websocket: WebSocketServerProtocol, client_id: str, hostname: str, ip: str, version: str = "1.0.0", username: str = "", base_client_id: str = ""):
        self.websocket = websocket
        self.client_id = client_id
        self.base_client_id = base_client_id or client_id
        self.username = username
        self.hostname = hostname
        self.ip = ip
        self.version = version
        self.update_status = ""
        self.power_status = ""
        self.connected_at = time.strftime("%H:%M:%S")
        self.last_seen = time.time()
        self.current_browser = "Tidak aktif"
        self.current_title = "Belum ada aktivitas"
        self.current_url = ""
        self.is_last_blocked = False
        self.last_matched_rule = ""
        self.violation_count = 0

http.server.ThreadingHTTPServer.allow_reuse_address = True

def get_or_create_web_token() -> str:
    """Kode akses dashboard HP, dibuat sekali dan disimpan di folder konfigurasi server.

    Wajib dipakai bila dashboard diakses lewat tunnel/publik (Cloudflare Tunnel
    dan sejenisnya). Di jaringan lokal sendiri tidak diminta,
    supaya pemakaian di rumah tetap tanpa ribet.
    """
    try:
        token_path = os.path.join(os.path.dirname(get_config_file()), "web_token.txt")
        if os.path.exists(token_path):
            token = open(token_path, encoding="utf-8").read().strip()
            if len(token) >= 16:
                return token
        token = secrets.token_urlsafe(24)
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "w", encoding="utf-8") as f:
            f.write(token)
        return token
    except Exception:
        return ""


class UpdateHTTPHandler(http.server.BaseHTTPRequestHandler):
    """Handler HTTP untuk melayani download ClientAgent.exe ke client, dengan dukungan Range (resume unduhan)."""
    protocol_version = "HTTP/1.1"

    # -- Dashboard HP -------------------------------------------------
    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _engine(self):
        return getattr(self.server, "engine", None)

    def _provided_token(self) -> str:
        token = self.headers.get("X-Web-Token") or ""
        if not token and "?" in self.path:
            from urllib.parse import parse_qs, urlparse
            token = (parse_qs(urlparse(self.path).query).get("token") or [""])[0]
        return token.strip()

    def _token_required(self) -> bool:
        """Token wajib bila request datang lewat tunnel/proxy atau dari IP publik.

        Cloudflare Tunnel meneruskan request dari localhost tapi selalu
        menyertakan header Cf-Connecting-Ip, jadi jalur itu tetap terkunci.
        Jaringan lokal (IP tidak global, tanpa header proxy) bebas token.
        """
        if self.headers.get("Cf-Connecting-Ip") or self.headers.get("X-Forwarded-For"):
            return True
        try:
            return ipaddress.ip_address(self.client_address[0]).is_global
        except Exception:
            return True

    def _authorized(self) -> bool:
        if not self._token_required():
            return True
        expected = get_or_create_web_token()
        return bool(expected) and secrets.compare_digest(self._provided_token(), expected)

    def do_POST(self):
        if self.path.split("?")[0] != "/api/action":
            self.send_error(404)
            return
        if not self._authorized():
            self._send_json({"ok": False, "error": "Kode akses salah atau belum diisi."}, 401)
            return
        engine = self._engine()
        if engine is None:
            self._send_json({"ok": False, "error": "Server belum siap."}, 503)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._send_json({"ok": False, "error": "Data perintah tidak terbaca."}, 400)
            return
        ok, error = engine.handle_web_action(data)
        self._send_json({"ok": ok, "error": error}, 200 if ok else 400)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            if not self._authorized():
                body = ("<meta charset=utf-8><title>RemoteWebMonitor</title>"
                        "<body style='font-family:sans-serif;padding:24px'>"
                        "<h2>Kode akses dibutuhkan</h2><p>Dashboard ini diakses lewat "
                        "tunnel/publik. Isi kode akses server di aplikasi HP "
                        "(tampil di log Server Admin, tersimpan di web_token.txt).</p>"
                        ).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = DASHBOARD_HTML.replace("__WEB_TOKEN__", self._provided_token()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/state":
            if not self._authorized():
                self._send_json({"ok": False, "error": "Kode akses salah atau belum diisi."}, 401)
                return
            engine = self._engine()
            if engine is None:
                self._send_json({"ok": False, "error": "Server belum siap."}, 503)
                return
            self._send_json(engine.web_state())
            return
        if path != "/ClientAgent.exe":
            self.send_error(404)
            return
        exe_path = RemoteServerEngine.find_client_exe_path()
        if not exe_path or not os.path.exists(exe_path):
            self.send_error(404, "File ClientAgent.exe tidak ditemukan di server.")
            return

        try:
            file_size = os.path.getsize(exe_path)

            # Dukungan Range: client yang unduhannya putus bisa melanjutkan dari posisi terakhir
            start = 0
            status = 200
            range_header = self.headers.get("Range")
            if range_header and range_header.startswith("bytes="):
                try:
                    start = int(range_header[6:].split("-")[0] or 0)
                    if 0 < start < file_size:
                        status = 206
                    else:
                        start = 0
                except Exception:
                    start = 0

            length = file_size - start
            self.send_response(status)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="ClientAgent.exe"')
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{file_size - 1}/{file_size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()

            with open(exe_path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    remaining -= len(chunk)
        except Exception as e:
            try:
                self.send_error(500, f"Error: {e}")
            except Exception:
                pass

    def log_message(self, format, *args):
        # Mute logging console HTTP request bawaan
        pass

def filter_clients_by_query(clients: Dict[str, "ClientSession"], query: str) -> Dict[str, "ClientSession"]:
    """Saring daftar client berdasarkan potongan alamat IP atau nama PC (untuk kotak pencarian di GUI server)."""
    q = (query or "").strip().lower()
    if not q:
        return dict(clients)
    return {
        cid: s for cid, s in clients.items()
        if q in (getattr(s, "ip", "") or "").lower() or q in (getattr(s, "hostname", "") or "").lower()
    }

class RemoteServerEngine:
    def __init__(self, port: int = 8765):
        self.port = port
        self.http_port = port + 1
        self.clients: Dict[str, ClientSession] = {}
        self.ws_to_id: Dict[WebSocketServerProtocol, str] = {}
        self.is_running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._server = None
        self._httpd: Optional[http.server.ThreadingHTTPServer] = None

        self.active_rules: List[str] = []

        # Callbacks untuk GUI
        self.on_log: Optional[Callable[[str], None]] = None
        self.on_clients_changed: Optional[Callable[[], None]] = None
        self.on_activity_received: Optional[Callable[[str, dict], None]] = None
        self.on_rules_changed: Optional[Callable[[List[str]], None]] = None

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
                self._safe_print(f"[SERVER] {message} (UI error: {e})")
        else:
            self._safe_print(f"[SERVER] {message}")

    def _notify_clients_changed(self):
        """Pemberitahuan perubahan daftar client dengan penanganan error aman."""
        if self.on_clients_changed:
            try:
                self.on_clients_changed()
            except Exception as e:
                print(f"[CLIENTS_CHANGED ERROR] {e}")

    @staticmethod
    def find_client_exe_path() -> Optional[str]:
        """Menemukan lokasi file ClientAgent.exe di server."""
        base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        import glob
        for d in [os.path.join(base_dir, "dist"), base_dir, os.path.join(os.environ.get("LOCALAPPDATA", ""), "RemotePCWebMonitor")]:
            if os.path.exists(d):
                direct = os.path.join(d, "ClientAgent.exe")
                if os.path.exists(direct):
                    return direct
                m = glob.glob(os.path.join(d, "ClientAgent*.exe"))
                if m:
                    return m[0]
        return None

    @staticmethod
    def get_local_ip() -> str:
        """Mendapatkan alamat IP lokal PC Server dalam jaringan WiFi/LAN."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def start(self, host: str = "0.0.0.0"):
        if self.is_running:
            return
        self.is_running = True
        
        # 1. Jalankan WebSocket server
        self._thread = threading.Thread(target=self._run_event_loop, args=(host,), daemon=True)
        self._thread.start()

        # 2. Jalankan HTTP Update Server di port port + 1 (misal: 8766)
        self._start_http_update_server(host)

    def _start_http_update_server(self, host: str):
        """Memulai layanan file HTTP lokal untuk mendistribusikan file update ClientAgent.exe."""
        try:
            self._httpd = http.server.ThreadingHTTPServer((host, self.http_port), UpdateHTTPHandler)
            self._httpd.engine = self
            threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
            local_ip = self.get_local_ip()
            self.log(f"Kontrol dari HP aktif di http://{local_ip}:{self.http_port}/ (buka alamat ini di aplikasi HP)")
            self.log(f"Kode akses HP untuk tunnel/publik: {get_or_create_web_token()} (jaringan lokal tidak perlu kode)")
        except Exception as e:
            self.log(f"Peringatan: Gagal menjalankan HTTP update server di port {self.http_port}: {e}")

    def _run_event_loop(self, host: str):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._start_server(host))
        self._loop.run_forever()

    async def _start_server(self, host: str):
        try:
            self._server = await websockets.serve(self._handle_client, host, self.port)
            local_ip = self.get_local_ip()
            self.log(f"Server Admin aktif di ws://{local_ip}:{self.port} (Siap menerima client)")
        except Exception as e:
            self.log(f"Gagal menjalankan server: {e}")
            self.is_running = False

    async def _handle_client(self, websocket: WebSocketServerProtocol):
        remote_ip = websocket.remote_address[0]
        temp_id = f"{remote_ip}:{websocket.remote_address[1]}"
        client_session: Optional[ClientSession] = None

        try:
            async for raw_msg in websocket:
                msg = parse_message(raw_msg)
                mtype = msg.get("type")
                payload = msg.get("payload", {})

                if mtype == TYPE_REGISTER:
                    client_id = payload.get("client_id", temp_id)
                    hostname = payload.get("hostname", "Unknown-PC")
                    client_version = payload.get("version", "1.0.0")
                    client_session = ClientSession(
                        websocket, client_id, hostname, remote_ip, version=client_version,
                        username=str(payload.get("username", "") or ""),
                        base_client_id=str(payload.get("base_client_id", "") or client_id),
                    )
                    
                    self.clients[client_id] = client_session
                    self.ws_to_id[websocket] = client_id
                    self.log(f"🟢 PC Client Terhubung: {hostname}" + (f" · user {client_session.username}" if client_session.username else "") + f" ({remote_ip}) [Versi: v{client_version}]")

                    if self.active_rules:
                        sync_msg = create_message(TYPE_UPDATE_RULES, {"rules": self.active_rules})
                        await websocket.send(sync_msg)

                    if self.on_clients_changed:
                        self._notify_clients_changed()

                elif mtype == TYPE_URL_ACTIVITY:
                    if client_session:
                        client_session.last_seen = time.time()
                        client_session.current_browser = payload.get("browser", "Browser")
                        client_session.current_title = payload.get("title", "")
                        client_session.current_url = payload.get("url_snippet", "")
                        is_blocked = payload.get("is_blocked", False)
                        client_session.is_last_blocked = is_blocked
                        client_session.last_matched_rule = payload.get("matched_rule", "")

                        if is_blocked:
                            client_session.violation_count += 1
                            self.log(f"🚨 [BLOKIR] {client_session.hostname} mencoba membuka: '{client_session.current_title[:40]}' -> TAB DITUTUP OTOMATIS!")

                        # Simpan ke riwayat database lokal secara non-blocking di background thread
                        threading.Thread(
                            target=add_history_entry,
                            args=(
                                client_session.client_id,
                                client_session.hostname,
                                client_session.ip,
                                client_session.current_browser,
                                client_session.current_title,
                                client_session.current_url,
                                is_blocked,
                                client_session.last_matched_rule
                            ),
                            daemon=True
                        ).start()

                        if self.on_clients_changed:
                            self._notify_clients_changed()

                elif mtype == TYPE_UPDATE_PROGRESS:
                    if client_session:
                        status = payload.get("status", "")
                        percent = payload.get("percent", 0)
                        client_session.update_status = f"{status} ({percent}%)"
                        if status == "downloading":
                            self.log(f"📥 [UPDATE] {client_session.hostname} sedang mengunduh: {percent}%")
                        elif status == "installing":
                            self.log(f"⚙️ [UPDATE] {client_session.hostname} sedang memasang file baru...")
                        elif status == "failed":
                            detail = payload.get("detail", "")
                            suffix = f" Penyebab: {detail}" if detail else ""
                            self.log(f"❌ [UPDATE] {client_session.hostname} gagal mengunduh update.{suffix}")
                        
                        if self.on_clients_changed:
                            self._notify_clients_changed()

                elif mtype == TYPE_CLEANUP_RESULT:
                    if client_session:
                        client_session.last_seen = time.time()
                        gagal = payload.get("mei_failed", 0)
                        suffix = f", {gagal} folder gagal (sedang dipakai)" if gagal else ""
                        self.log(
                            f"🧹 [BERSIH] {client_session.hostname}: {payload.get('mei_deleted', 0)} folder _MEI + "
                            f"{payload.get('files_deleted', 0)} file sisa update terhapus{suffix}."
                        )


        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception:
            pass
        finally:
            if websocket in self.ws_to_id:
                cid = self.ws_to_id.pop(websocket)
                if cid in self.clients:
                    hname = self.clients[cid].hostname
                    del self.clients[cid]
                    self.log(f"🔴 PC Client Terputus: {hname} ({remote_ip})")
                    if self.on_clients_changed:
                        self._notify_clients_changed()

    def web_state(self) -> dict:
        """Keadaan server untuk dashboard HP."""
        return {
            "mode": "lan",
            "version": APP_VERSION,
            "rules": list(self.active_rules),
            "clients": [
                {
                    "client_id": c.client_id,
                    "base_client_id": c.base_client_id,
                    "username": c.username,
                    "hostname": c.hostname,
                    "ip": c.ip,
                    "version": c.version,
                    "connected_at": c.connected_at,
                    "current_browser": c.current_browser,
                    "current_title": c.current_title,
                    "current_url": c.current_url,
                    "is_last_blocked": c.is_last_blocked,
                    "last_matched_rule": c.last_matched_rule,
                    "violation_count": c.violation_count,
                    "update_status": c.update_status,
                    "power_status": c.power_status,
                }
                for c in self.clients.values()
            ],
        }

    def handle_web_action(self, data: dict):
        """Jalankan perintah dari dashboard HP. Balik (berhasil, pesan_error)."""
        action = str(data.get("action") or "")
        client_id = str(data.get("client_id") or "")
        power = str(data.get("power") or "")
        if action == "force_close":
            if client_id not in self.clients:
                return False, "PC itu sudah tidak terhubung."
            self.send_force_close_to_client(client_id, mode="window" if data.get("mode") == "window" else "tab")
            return True, ""
        if action in ("power", "power_all"):
            if power not in ("shutdown", "restart", "cancel"):
                return False, "Perintah daya tidak dikenal."
            if action == "power_all":
                if not self.clients:
                    return False, "Belum ada PC client yang terhubung."
                self.broadcast_power_command(power, delay=5)
                return True, ""
            if not self.send_power_command(client_id, power, delay=5):
                return False, "PC itu sudah tidak terhubung."
            return True, ""
        if action in ("banner", "banner_all"):
            text = str(data.get("text") or "").strip()[:500]
            if not text:
                return False, "Pesan bannernya kosong."
            msg_text = create_message(TYPE_BANNER_MESSAGE, {"text": text})
            if action == "banner_all":
                if not self.clients:
                    return False, "Belum ada PC client yang terhubung."
                self._broadcast(msg_text)
                return True, ""
            session = self.clients.get(client_id)
            if not session:
                return False, "PC itu sudah tidak terhubung."
            self._send_to_ws(session.websocket, msg_text)
            return True, ""
        if action in ("add_rule", "remove_rule"):
            rule = str(data.get("rule") or "").strip().lower()
            if not rule:
                return False, "Aturannya kosong."
            rules = list(self.active_rules)
            if action == "add_rule":
                if rule in rules:
                    return False, f"Aturan '{rule}' sudah ada."
                rules.append(rule)
            else:
                if rule not in rules:
                    return False, f"Aturan '{rule}' tidak ada."
                rules.remove(rule)
            save_blocked_domains(rules)
            self.broadcast_rules(rules)
            if self.on_rules_changed:
                try:
                    self.on_rules_changed(list(rules))
                except Exception:
                    pass
            self.log(f"Aturan diubah dari HP: {action} '{rule}'.")
            return True, ""
        if action == "update_all":
            if not self.clients:
                return False, "Belum ada PC client yang terhubung."
            self.broadcast_update()
            return True, ""
        if action == "update_client":
            if not self.update_single_client(client_id):
                return False, "PC itu sudah tidak terhubung."
            return True, ""
        if action == "cleanup_all":
            if not self.clients:
                return False, "Belum ada PC client yang terhubung."
            self.broadcast_cleanup()
            return True, ""
        if action == "cleanup_client":
            if not self.send_cleanup_to_client(client_id):
                return False, "PC itu sudah tidak terhubung."
            return True, ""
        return False, "Perintah tidak dikenal."

    def broadcast_rules(self, rules: List[str]):
        """Kirim daftar aturan kata kunci/domain terbaru ke SEMUA client."""
        self.active_rules = rules
        msg = create_message(TYPE_UPDATE_RULES, {"rules": rules})
        self._broadcast(msg)
        self.log(f"Mengirim aturan pemblokiran ({len(rules)} kata kunci) ke {len(self.clients)} client.")

    def _client_exe_sha256(self) -> str:
        """SHA-256 file ClientAgent.exe yang akan disajikan ke client (di-cache per path+ukuran+mtime).

        Client memeriksa hash ini sesudah mengunduh: file yang terpotong/rusak di jalan
        pasti ketahuan dan ditolak, tidak jadi terpasang.
        """
        try:
            exe_path = self.find_client_exe_path()
            if not exe_path or not os.path.exists(exe_path):
                return ""
            stat = os.stat(exe_path)
            cache_key = (exe_path, stat.st_size, int(stat.st_mtime))
            cached = getattr(self, "_sha_cache", None)
            if cached and cached[0] == cache_key:
                return cached[1]
            h = hashlib.sha256()
            with open(exe_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            digest = h.hexdigest()
            self._sha_cache = (cache_key, digest)
            return digest
        except Exception:
            return ""

    def _official_client_sha256(self, version: str) -> str:
        """Hash SHA-256 resmi ClientAgent.exe versi tujuan dari GitHub API (di-cache per versi).

        Hash inilah yang dipakai client untuk verifikasi - BUKAN hash file lokal server,
        karena file lokal bisa saja sisa versi lama (penyebab update client berputar/loop).
        """
        cache = getattr(self, "_digest_cache", None)
        if cache is None:
            cache = self._digest_cache = {}
        if version not in cache:
            try:
                from server.github_updater import fetch_release_digests
                cache[version] = fetch_release_digests(version).get("clientagent.exe", "")
            except Exception:
                cache[version] = ""
        return cache[version]

    def _update_payload_sha256(self, version: str) -> str:
        """Tentukan hash verifikasi untuk payload update: utamakan hash resmi GitHub versi tujuan."""
        official = self._official_client_sha256(version)
        local = self._client_exe_sha256()
        if official and local and official.lower() != local.lower():
            self.log(
                f"⚠️ File ClientAgent.exe lokal server TIDAK cocok dengan rilis resmi v{version}. "
                "Client akan diarahkan mengambil file dari GitHub; verifikasi memakai hash resmi."
            )
        return official or local

    @staticmethod
    def _github_client_url(version: str) -> str:
        """URL unduhan ClientAgent.exe langsung dari GitHub Releases untuk sebuah versi."""
        return f"https://github.com/wandiapriliyandi/remoteweb/releases/download/v{version}/ClientAgent.exe"

    def broadcast_update(self, version: str = APP_VERSION, changelog: str = "") -> int:
        """Kirim perintah pembaruan versi ke SEMUA client yang online."""
        local_ip = self.get_local_ip()
        download_url = self._github_client_url(version)

        payload = {
            "version": version,
            "download_url": download_url,
            "github_url": self._github_client_url(version),
            "changelog": changelog or f"Pembaruan fitur versi {version}",
            "sha256": ""
        }
        msg = create_message(TYPE_UPDATE_AVAILABLE, payload)
        self._broadcast(msg)
        count = len(self.clients)
        self.log(f"🚀 Menyiarkan instruksi update v{version} ke {count} PC Client.")
        return count

    def update_single_client(self, client_id: str, version: str = APP_VERSION, changelog: str = "") -> bool:
        """Kirim perintah pembaruan versi ke SATU client tertentu."""
        session = self.clients.get(client_id)
        if not session:
            return False

        local_ip = self.get_local_ip()
        download_url = self._github_client_url(version)
        payload = {
            "version": version,
            "download_url": download_url,
            "github_url": self._github_client_url(version),
            "changelog": changelog or f"Pembaruan fitur versi {version}",
            "sha256": ""
        }
        msg = create_message(TYPE_UPDATE_AVAILABLE, payload)
        self._send_to_ws(session.websocket, msg)
        self.log(f"🚀 Mengirim instruksi update v{version} ke {session.hostname}.")
        return True

    def send_cleanup_to_client(self, client_id: str) -> bool:
        """Perintah ke SATU client: hapus folder sisa _MEI & file unduhan update sisa di Temp PC itu."""
        session = self.clients.get(client_id)
        if not session:
            return False
        msg = create_message(TYPE_CLEANUP_CLIENT, {})
        self._send_to_ws(session.websocket, msg)
        self.log(f"🧹 Perintah pembersihan folder sisa dikirim ke {session.hostname}.")
        return True

    def broadcast_cleanup(self) -> int:
        """Perintah pembersihan folder sisa ke SEMUA client yang online."""
        count = 0
        for cid in list(self.clients.keys()):
            if self.send_cleanup_to_client(cid):
                count += 1
        return count

    def send_force_close_to_client(self, client_id: str, mode: str = "tab"):
        """Kirim perintah paksa tutup tab atau jendela browser ke SATU client."""
        session = self.clients.get(client_id)
        if session:
            msg = create_message(TYPE_FORCE_CLOSE, {"mode": mode})
            self._send_to_ws(session.websocket, msg)
            action_desc = "TUTUP SELURUH JENDELA" if mode == "window" else "TUTUP TAB"
            self.log(f"Mengirim perintah {action_desc} ke client {session.hostname}.")

    def send_power_command(self, client_id: str, action: str, delay: int = 5, message: str = "") -> bool:
        """Kirim perintah kontrol daya (shutdown/restart/cancel) ke SATU client tertentu."""
        session = self.clients.get(client_id)
        if not session:
            return False
        payload = {
            "action": action,
            "delay": delay,
            "message": message or f"Perintah {action.upper()} dari Server Admin."
        }
        msg = create_message(TYPE_POWER_ACTION, payload)
        session.power_status = f"Sedang {action}..."
        self._send_to_ws(session.websocket, msg)
        self.log(f"⚡ Perintah {action.upper()} dikirim ke client '{session.hostname}' ({session.ip}).")
        if self.on_clients_changed:
            self._notify_clients_changed()
        return True

    def broadcast_power_command(self, action: str, delay: int = 5, message: str = "") -> int:
        """Kirim perintah kontrol daya (shutdown/restart/cancel) ke SEMUA client yang online."""
        if not self.clients:
            return 0
        payload = {
            "action": action,
            "delay": delay,
            "message": message or f"Perintah massal {action.upper()} dari Server Admin."
        }
        msg = create_message(TYPE_POWER_ACTION, payload)
        for s in self.clients.values():
            s.power_status = f"Sedang {action}..."
        self._broadcast(msg)
        count = len(self.clients)
        self.log(f"⚡ Perintah massal {action.upper()} dikirim ke {count} PC Client.")
        if self.on_clients_changed:
            self._notify_clients_changed()
        return count

    def _broadcast(self, msg: str):
        if not self._loop or not self.is_running:
            return
        for session in list(self.clients.values()):
            asyncio.run_coroutine_threadsafe(session.websocket.send(msg), self._loop)

    def _send_to_ws(self, ws: WebSocketServerProtocol, msg: str):
        if not self._loop or not self.is_running:
            return
        asyncio.run_coroutine_threadsafe(ws.send(msg), self._loop)

    def stop(self):
        self.is_running = False
        if self._httpd:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
        if self._server and self._loop:
            try:
                self._loop.call_soon_threadsafe(self._server.close)
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
