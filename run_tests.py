#!/usr/bin/env python3
"""
Suite Pengujian Otomatis (Automated Test Suite) untuk RemoteWebMonitor.
Dijalankan secara otomatis sebelum kompilasi atau push ke GitHub.
"""
import os
import sys
import unittest
import py_compile
import tempfile
import sqlite3
import threading

# Pastikan direktori root masuk sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from shared.protocol import (
    APP_VERSION,
    create_message,
    parse_message,
    is_newer_version,
    TYPE_REGISTER,
    TYPE_URL_ACTIVITY,
    TYPE_POWER_ACTION
)
from server.storage import load_blocked_domains, save_blocked_domains, get_config_file
from server.history_db import get_db_path, init_db, add_history_entry, get_history
from client.config import load_client_config, save_client_config
from server.github_updater import check_github_update, get_server_exe_path, get_client_cache_path, ensure_client_exe_available


class TestSyntax(unittest.TestCase):
    """Memastikan semua file Python dalam proyek bebas dari kesalahan sintaks."""
    def test_all_python_files_compile(self):
        targets = ["client", "server", "shared", "installer"]
        root_scripts = ["run_client.py", "run_server.py", "bump_version.py"]

        files_to_test = []
        for d in targets:
            dp = os.path.join(BASE_DIR, d)
            if os.path.exists(dp):
                for root, _, files in os.walk(dp):
                    for f in files:
                        if f.endswith(".py"):
                            files_to_test.append(os.path.join(root, f))

        for rs in root_scripts:
            rsp = os.path.join(BASE_DIR, rs)
            if os.path.exists(rsp):
                files_to_test.append(rsp)

        self.assertTrue(len(files_to_test) > 5, "Harus menemukan file Python untuk diuji")

        for fpath in files_to_test:
            try:
                py_compile.compile(fpath, doraise=True)
            except py_compile.PyCompileError as e:
                self.fail(f"Kesalahan sintaks pada {fpath}:\n{e}")


class TestProtocol(unittest.TestCase):
    """Pengujian logika protokol komunikasi dan perbandingan versi."""
    def test_semantic_versioning_comparison(self):
        self.assertTrue(is_newer_version("1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("1.3.0", "1.2.5"))
        self.assertTrue(is_newer_version("2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("1.2.0", "1.2.1"))
        self.assertFalse(is_newer_version("1.2.0", "1.2.0"))

    def test_message_creation_and_parsing(self):
        msg = create_message(TYPE_REGISTER, {"hostname": "PC-LAB-01", "ip": "192.168.1.50"})
        parsed = parse_message(msg)
        self.assertEqual(parsed["type"], TYPE_REGISTER)
        self.assertEqual(parsed["payload"]["hostname"], "PC-LAB-01")
        self.assertEqual(parsed["payload"]["ip"], "192.168.1.50")

    def test_malformed_message_handling(self):
        bad_msg = "{invalid_json: true"
        parsed = parse_message(bad_msg)
        self.assertEqual(parsed["type"], "UNKNOWN")

    def test_power_action_message(self):
        msg = create_message(TYPE_POWER_ACTION, {
            "action": "shutdown",
            "delay": 5,
            "message": "Test shutdown"
        })
        parsed = parse_message(msg)
        self.assertEqual(parsed["type"], TYPE_POWER_ACTION)
        self.assertEqual(parsed["payload"]["action"], "shutdown")
        self.assertEqual(parsed["payload"]["delay"], 5)

    def test_power_commands_engine(self):
        from server.server_core import RemoteServerEngine
        engine = RemoteServerEngine(port=18765)
        count = engine.broadcast_power_command("restart", delay=5)
        self.assertEqual(count, 0)
        res = engine.send_power_command("non_existent_client", "shutdown")
        self.assertFalse(res)


class TestStorageAndDatabase(unittest.TestCase):
    """Memastikan izin tulis dan akses database di AppData berjalan lancar."""
    def test_database_path_and_crud(self):
        db_path = get_db_path()
        self.assertTrue("AppData" in db_path or "RemotePCWebMonitor" in db_path)
        init_db()

        # Tambah entri riwayat simulasi
        success = add_history_entry(
            client_id="test_client_001",
            hostname="TEST-PC",
            ip_address="127.0.0.1",
            browser="Google Chrome",
            title="Halaman Pengujian Antigravity",
            url_snippet="https://example.com/test",
            is_blocked=False,
            matched_rule=""
        )
        self.assertTrue(success, "Harus berhasil menyimpan entri riwayat ke SQLite")

        history = get_history(limit=5)
        self.assertTrue(len(history) > 0, "Harus bisa membaca riwayat yang baru disimpan")

    def test_blocked_domains_storage(self):
        cfg_file = get_config_file()
        self.assertTrue("AppData" in cfg_file or "RemotePCWebMonitor" in cfg_file)
        domains = load_blocked_domains()
        self.assertIsInstance(domains, list)
        self.assertTrue(len(domains) > 0)

        # Simpan dan muat kembali
        test_domain = "test-domain-unique-xyz"
        if test_domain not in domains:
            domains.append(test_domain)
        save_blocked_domains(domains)

        reloaded = load_blocked_domains()
        self.assertIn(test_domain, reloaded)

        # Bersihkan test domain
        reloaded.remove(test_domain)
        save_blocked_domains(reloaded)

    def test_client_config_storage(self):
        cfg = load_client_config()
        self.assertIn("client_id", cfg)
        self.assertIn("server_ip", cfg)
        self.assertIn("server_port", cfg)


class TestGitHubUpdaterModule(unittest.TestCase):
    """Pengujian modul update GitHub."""
    def test_check_update_structure(self):
        # Memastikan check_github_update tidak melempar uncaught exception
        res = check_github_update()
        self.assertIn("has_update", res)
        self.assertIn("latest_version", res)
        self.assertIn("current_version", res)
        self.assertEqual(res["current_version"], APP_VERSION)

    def test_get_server_exe_path(self):
        path = get_server_exe_path()
        self.assertTrue(path.endswith(".exe") or "ServerAdmin" in path)

    def test_client_cache_path(self):
        path = get_client_cache_path()
        self.assertTrue(path.endswith("ClientAgent.exe"))
        self.assertIn("RemotePCWebMonitor", path)

    def test_ensure_client_exe_structure(self):
        # Hasil harus selalu berbentuk dict lengkap; path terisi bila file lokal
        # tersedia atau unduhan GitHub berhasil, error terisi bila keduanya gagal.
        res = ensure_client_exe_available()
        self.assertIn("path", res)
        self.assertIn("version", res)
        self.assertIn("source", res)
        if res["path"]:
            self.assertTrue(os.path.exists(res["path"]))
            self.assertIn(res["source"], ("local", "github"))
        else:
            self.assertIsNotNone(res["error"])


class TestUpdateDownloadResume(unittest.TestCase):
    """Pengujian server file update (Range/resume) dan unduhan client yang bisa dilanjutkan."""

    def setUp(self):
        import http.server
        from server.server_core import RemoteServerEngine, UpdateHTTPHandler
        self._engine_cls = RemoteServerEngine
        self._orig_find = RemoteServerEngine.find_client_exe_path
        self.tmp = tempfile.mkdtemp()
        self.dummy = os.path.join(self.tmp, "ClientAgent.exe")
        self.content = b"MZ" + os.urandom(2 * 1024 * 1024)
        with open(self.dummy, "wb") as f:
            f.write(self.content)
        RemoteServerEngine.find_client_exe_path = staticmethod(lambda: self.dummy)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), UpdateHTTPHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
        self._engine_cls.find_client_exe_path = self._orig_find

    def test_range_request_returns_partial_content(self):
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/ClientAgent.exe",
            headers={"Range": "bytes=1000-"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
            self.assertEqual(resp.status, 206)
            self.assertEqual(len(body), len(self.content) - 1000)
            self.assertEqual(body, self.content[1000:])

    def test_client_download_resumes_from_partial_file(self):
        from client.updater import download_file_with_progress
        dest = os.path.join(self.tmp, "unduhan.exe")
        with open(dest, "wb") as f:
            f.write(self.content[:500000])
        ok = download_file_with_progress(f"http://127.0.0.1:{self.port}/ClientAgent.exe", dest)
        self.assertTrue(ok)
        with open(dest, "rb") as f:
            self.assertEqual(f.read(), self.content)


class TestNotifyClientsChanged(unittest.TestCase):
    """Regresi bug v1.6.11: _notify_clients_changed dulu memanggil dirinya sendiri (rekursi)
    sehingga callback GUI tidak pernah terpanggil dan daftar client di server selalu tampil 0."""

    def test_callback_gui_benar_benar_terpanggil(self):
        from server.server_core import RemoteServerEngine
        engine = RemoteServerEngine(port=18771)
        panggilan = []
        engine.on_clients_changed = lambda: panggilan.append(1)
        engine._notify_clients_changed()
        self.assertEqual(len(panggilan), 1)


class TestOldVersionClientConnects(unittest.TestCase):
    """Client versi lama (beda versi dengan server) harus tetap bisa terhubung & terdaftar."""

    def test_register_client_versi_lama_dan_baru(self):
        import time as _time
        from websockets.sync.client import connect as ws_connect
        from server.server_core import RemoteServerEngine
        from shared.protocol import create_message, TYPE_REGISTER

        engine = RemoteServerEngine(port=18772)
        berubah = []
        engine.on_clients_changed = lambda: berubah.append(1)
        engine.start("127.0.0.1")
        try:
            # Tunggu server siap menerima koneksi (event loop berjalan di thread lain)
            ws = None
            for _ in range(100):
                try:
                    ws = ws_connect("ws://127.0.0.1:18772", open_timeout=2)
                    break
                except Exception:
                    _time.sleep(0.1)
            self.assertIsNotNone(ws, "Server tidak siap menerima koneksi")
            # Client versi sangat lama: payload minimal gaya lama
            with ws:
                ws.send(create_message(TYPE_REGISTER, {
                    "client_id": "client-lama-001",
                    "hostname": "PC-LAMA",
                    "version": "1.0.0"
                }))
                for _ in range(50):
                    if "client-lama-001" in engine.clients:
                        break
                    _time.sleep(0.1)
                # Asertasi dilakukan SELAGI koneksi masih terbuka (client dihapus saat putus)
                self.assertIn("client-lama-001", engine.clients)
                self.assertEqual(engine.clients["client-lama-001"].version, "1.0.0")
                self.assertGreaterEqual(len(berubah), 1)
        finally:
            engine.is_running = False


class TestUpdateHashVerification(unittest.TestCase):
    """Update dengan SHA-256 tidak cocok harus DITOLAK (file terpotong tidak boleh terpasang)."""

    def setUp(self):
        import http.server
        from server.server_core import RemoteServerEngine, UpdateHTTPHandler
        self._engine_cls = RemoteServerEngine
        self._orig_find = RemoteServerEngine.find_client_exe_path
        self.tmp = tempfile.mkdtemp()
        self.dummy = os.path.join(self.tmp, "ClientAgent.exe")
        self.content = b"MZ" + os.urandom(2 * 1024 * 1024)
        with open(self.dummy, "wb") as f:
            f.write(self.content)
        RemoteServerEngine.find_client_exe_path = staticmethod(lambda: self.dummy)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), UpdateHTTPHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
        self._engine_cls.find_client_exe_path = self._orig_find

    def test_file_sha256_matches_hashlib(self):
        import hashlib
        from client.updater import file_sha256
        self.assertEqual(file_sha256(self.dummy), hashlib.sha256(self.content).hexdigest())

    def test_server_computes_matching_sha256(self):
        import hashlib
        from server.server_core import RemoteServerEngine
        engine = RemoteServerEngine(port=18781)
        self.assertEqual(engine._client_exe_sha256(), hashlib.sha256(self.content).hexdigest())

    def test_perform_auto_update_rejects_wrong_hash(self):
        from client.updater import perform_auto_update
        # Di Windows variabel TEMP selalu ada; di lingkungan uji Linux perlu diset manual
        old_temp = os.environ.get("TEMP")
        os.environ["TEMP"] = self.tmp
        try:
            statuses = []
            ok = perform_auto_update(
                f"http://127.0.0.1:{self.port}/ClientAgent.exe",
                on_status=lambda status, percent, detail="": statuses.append((status, detail)),
                version="uji",
                expected_sha256="0" * 64
            )
        finally:
            if old_temp is None:
                os.environ.pop("TEMP", None)
            else:
                os.environ["TEMP"] = old_temp
        self.assertFalse(ok)
        gagal = [d for s, d in statuses if s == "failed"]
        self.assertTrue(gagal and "SHA-256" in gagal[0])


class TestServerUpdaterVerification(unittest.TestCase):
    """Pengunduh GitHub milik server: cek ukuran persis + verifikasi SHA-256 resmi."""

    CONTENT = b"MZ" + b"\x07" * (2 * 1024 * 1024)

    def setUp(self):
        import http.server
        content = self.CONTENT

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/truncated":
                    # Umumkan ukuran lebih besar dari isi sebenarnya lalu putus
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(content) + 5000))
                    self.end_headers()
                    self.wfile.write(content)
                    self.close_connection = True
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, format, *args):
                pass

        self.tmp = tempfile.mkdtemp()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass

    def test_parse_asset_digests(self):
        from server.github_updater import _parse_asset_digests
        data = {"assets": [
            {"name": "ServerAdmin.exe", "digest": "sha256:ABC123"},
            {"name": "ClientAgent.exe", "digest": "sha256:def456"},
            {"name": "Lainnya.exe", "digest": ""},
        ]}
        d = _parse_asset_digests(data)
        self.assertEqual(d.get("serveradmin.exe"), "abc123")
        self.assertEqual(d.get("clientagent.exe"), "def456")
        self.assertNotIn("lainnya.exe", d)

    def test_download_ok_with_correct_hash(self):
        import hashlib
        from server.github_updater import download_file_with_progress
        dest = os.path.join(self.tmp, "ok.exe")
        digest = hashlib.sha256(self.CONTENT).hexdigest()
        self.assertTrue(download_file_with_progress(
            f"http://127.0.0.1:{self.port}/ServerAdmin.exe", dest, expected_sha256=digest))
        self.assertTrue(os.path.exists(dest))

    def test_download_rejected_with_wrong_hash(self):
        from server.github_updater import download_file_with_progress
        dest = os.path.join(self.tmp, "bad.exe")
        self.assertFalse(download_file_with_progress(
            f"http://127.0.0.1:{self.port}/ServerAdmin.exe", dest, expected_sha256="0" * 64))
        self.assertFalse(os.path.exists(dest))

    def test_download_rejected_when_truncated(self):
        from server.github_updater import download_file_with_progress
        dest = os.path.join(self.tmp, "trunc.exe")
        self.assertFalse(download_file_with_progress(
            f"http://127.0.0.1:{self.port}/truncated", dest))
        self.assertFalse(os.path.exists(dest))


class TestCleanupLeftoverFolders(unittest.TestCase):
    """Fitur v1.7.14: perintah server untuk menghapus folder sisa _MEI & file update di Temp client."""

    def test_cleanup_removes_stale_mei_and_update_files_only(self):
        from client.updater import cleanup_leftover_folders
        tmp = tempfile.mkdtemp()
        mei_a = os.path.join(tmp, "_MEI111aaa")
        mei_b = os.path.join(tmp, "_MEI222bbb")
        mei_current = os.path.join(tmp, "_MEI999cur")
        for d in (mei_a, mei_b, mei_current):
            os.makedirs(d)
            with open(os.path.join(d, "python311.dll"), "wb") as f:
                f.write(b"x")
        leftover = os.path.join(tmp, "ClientAgent_update_1.6.10.exe")
        with open(leftover, "wb") as f:
            f.write(b"x")
        keep = os.path.join(tmp, "berkas_lain.txt")
        with open(keep, "wb") as f:
            f.write(b"jangan dihapus")

        res = cleanup_leftover_folders(temp_dir=tmp, current_mei=mei_current)

        self.assertEqual(res["mei_deleted"], 2)
        self.assertEqual(res["files_deleted"], 1)
        self.assertFalse(os.path.exists(mei_a))
        self.assertFalse(os.path.exists(mei_b))
        self.assertTrue(os.path.exists(mei_current))  # folder proses berjalan tidak disentuh
        self.assertFalse(os.path.exists(leftover))
        self.assertTrue(os.path.exists(keep))

    def test_cleanup_message_types_roundtrip(self):
        from shared.protocol import create_message, parse_message, TYPE_CLEANUP_CLIENT, TYPE_CLEANUP_RESULT
        msg = parse_message(create_message(TYPE_CLEANUP_RESULT, {"client_id": "x", "mei_deleted": 3}))
        self.assertEqual(msg["type"], TYPE_CLEANUP_RESULT)
        self.assertEqual(msg["payload"]["mei_deleted"], 3)
        msg2 = parse_message(create_message(TYPE_CLEANUP_CLIENT, {}))
        self.assertEqual(msg2["type"], TYPE_CLEANUP_CLIENT)


class TestClientUpdateFromGitHub(unittest.TestCase):
    """Fitur v1.8.14: client mengunduh update langsung dari GitHub (perintah dari server), LAN jadi cadangan."""

    def setUp(self):
        import http.server
        from server.server_core import RemoteServerEngine, UpdateHTTPHandler
        self._engine_cls = RemoteServerEngine
        self._orig_find = RemoteServerEngine.find_client_exe_path
        self.tmp = tempfile.mkdtemp()
        self.dummy = os.path.join(self.tmp, "ClientAgent.exe")
        self.content = b"MZ" + os.urandom(2 * 1024 * 1024)
        with open(self.dummy, "wb") as f:
            f.write(self.content)
        RemoteServerEngine.find_client_exe_path = staticmethod(lambda: self.dummy)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), UpdateHTTPHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
        self._engine_cls.find_client_exe_path = self._orig_find

    def test_download_with_retries_ok_and_hash_guard(self):
        import hashlib
        from client.updater import _download_with_retries
        url = f"http://127.0.0.1:{self.port}/ClientAgent.exe"
        dest = os.path.join(self.tmp, "dl.exe")
        digest = hashlib.sha256(self.content).hexdigest()
        self.assertTrue(_download_with_retries(url, dest, expected_sha256=digest, attempts=1))
        dest2 = os.path.join(self.tmp, "dl2.exe")
        self.assertFalse(_download_with_retries(url, dest2, expected_sha256="0" * 64, attempts=1))

    def test_perform_auto_update_tries_github_first_then_lan(self):
        import client.updater as upd
        urutan = []
        orig_download = upd._download_with_retries
        orig_batch = upd.run_detached_updater_batch
        old_temp = os.environ.get("TEMP")
        os.environ["TEMP"] = self.tmp
        try:
            def fake_download(url, destination, on_progress=None, expected_sha256="", attempts=3):
                urutan.append(url)
                return "lan" in url  # GitHub gagal, LAN berhasil
            upd._download_with_retries = fake_download
            upd.run_detached_updater_batch = lambda *a, **k: False  # cegah os._exit; jalur unduhan saja yang diuji
            ok = upd.perform_auto_update(
                "http://lan/ClientAgent.exe",
                version="uji",
                github_url="http://github/ClientAgent.exe"
            )
        finally:
            upd._download_with_retries = orig_download
            upd.run_detached_updater_batch = orig_batch
            if old_temp is None:
                os.environ.pop("TEMP", None)
            else:
                os.environ["TEMP"] = old_temp
        self.assertEqual(urutan, ["http://github/ClientAgent.exe", "http://lan/ClientAgent.exe"])
        self.assertFalse(ok)  # False hanya karena batch runner sengaja dibuat gagal

    def test_server_payload_includes_github_url(self):
        from server.server_core import RemoteServerEngine
        from shared.protocol import parse_message
        engine = RemoteServerEngine(port=18791)
        terkirim = []
        engine._broadcast = lambda msg: terkirim.append(msg)
        engine.broadcast_update("1.8.14")
        self.assertTrue(terkirim)
        payload = parse_message(terkirim[0])["payload"]
        self.assertTrue(payload["github_url"].endswith("/v1.8.14/ClientAgent.exe"))
        self.assertIn("download_url", payload)
        self.assertIn("sha256", payload)


class TestClientSearchFilter(unittest.TestCase):
    """Fitur v1.9.14: pencarian client di GUI server berdasarkan IP / nama PC."""

    def _clients(self):
        from types import SimpleNamespace
        return {
            "a": SimpleNamespace(ip="192.168.100.11", hostname="LAB1-PC01"),
            "b": SimpleNamespace(ip="192.168.100.12", hostname="LAB1-PC02"),
            "c": SimpleNamespace(ip="192.168.100.23", hostname="LAB2-PC01"),
        }

    def test_filter_by_ip_fragment(self):
        from server.server_core import filter_clients_by_query
        hasil = filter_clients_by_query(self._clients(), "100.23")
        self.assertEqual(list(hasil.keys()), ["c"])

    def test_filter_by_hostname_case_insensitive(self):
        from server.server_core import filter_clients_by_query
        hasil = filter_clients_by_query(self._clients(), "lab1")
        self.assertEqual(sorted(hasil.keys()), ["a", "b"])

    def test_filter_empty_query_returns_all(self):
        from server.server_core import filter_clients_by_query
        self.assertEqual(len(filter_clients_by_query(self._clients(), "")), 3)
        self.assertEqual(len(filter_clients_by_query(self._clients(), "   ")), 3)

    def test_filter_no_match_returns_empty(self):
        from server.server_core import filter_clients_by_query
        self.assertEqual(len(filter_clients_by_query(self._clients(), "10.99.99")), 0)


class TestClientCheckUpdate(unittest.TestCase):
    """Fitur v1.10.14: tombol Cek Update di aplikasi client (periksa rilis terbaru di GitHub)."""

    def test_parse_latest_tag(self):
        from client.updater import _parse_latest_tag
        self.assertEqual(
            _parse_latest_tag("https://github.com/wandiapriliyandi/remoteweb/releases/tag/v1.10.14"),
            "1.10.14"
        )

    def test_client_download_url(self):
        from client.updater import client_download_url
        self.assertTrue(client_download_url("1.10.14").endswith("/v1.10.14/ClientAgent.exe"))

    def test_parse_client_digest(self):
        from client.updater import _parse_client_digest
        data = {"assets": [
            {"name": "ServerAdmin.exe", "digest": "sha256:AAAA"},
            {"name": "ClientAgent.exe", "digest": "sha256:BBcc11"},
        ]}
        self.assertEqual(_parse_client_digest(data), "bbcc11")
        self.assertEqual(_parse_client_digest({"assets": []}), "")


class TestUpdateLoopFix(unittest.TestCase):
    """Perbaikan v1.10.15: update client berputar (loop) & versi tidak pernah naik dari 1.6.7."""

    def test_target_exe_prioritizes_running_exe(self):
        # Bila ada dua salinan, yang ditimpa WAJIB salinan yang sedang berjalan,
        # bukan salinan di AppData yang tidak pernah dijalankan.
        import sys as _sys
        from unittest import mock
        import client.updater as cu
        with tempfile.TemporaryDirectory() as td:
            appdata = os.path.join(td, "AppData")
            installed_dir = os.path.join(appdata, "RemotePCWebMonitor")
            os.makedirs(installed_dir)
            with open(os.path.join(installed_dir, "ClientAgent.exe"), "wb") as f:
                f.write(b"APPADATA-COPY")
            running = os.path.join(td, "elsewhere", "ClientAgent.exe")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": appdata}), \
                 mock.patch.object(_sys, "executable", running), \
                 mock.patch.object(_sys, "frozen", True, create=True):
                self.assertEqual(cu.get_target_exe_path(), running)

    def test_cleanup_other_copies(self):
        from unittest import mock
        import client.updater as cu
        with tempfile.TemporaryDirectory() as td:
            appdata = os.path.join(td, "AppData")
            installed_dir = os.path.join(appdata, "RemotePCWebMonitor")
            os.makedirs(installed_dir)
            dup = os.path.join(installed_dir, "ClientAgent.exe")
            with open(dup, "wb") as f:
                f.write(b"OLD-DUP")
            run_dir = os.path.join(td, "run")
            os.makedirs(run_dir)
            target = os.path.join(run_dir, "ClientAgent.exe")
            with open(target, "wb") as f:
                f.write(b"RUNNING")
            stale = os.path.join(run_dir, "ClientAgent.exe.old_123")
            with open(stale, "wb") as f:
                f.write(b"STALE")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": appdata}):
                cu.cleanup_other_copies(target)
            self.assertFalse(os.path.exists(dup))       # duplikat terhapus
            self.assertFalse(os.path.exists(stale))     # sisa .old_* terhapus
            self.assertTrue(os.path.exists(target))     # target tidak disentuh

    def test_update_attempt_guard(self):
        from client.updater import should_skip_update_attempt, mark_update_attempt
        cfg = {}
        self.assertFalse(should_skip_update_attempt(cfg, "1.10.15", now=1000.0))
        mark_update_attempt(cfg, "1.10.15", now=1000.0)
        self.assertTrue(should_skip_update_attempt(cfg, "1.10.15", now=1100.0))   # dlm jendela 30 mnt
        self.assertFalse(should_skip_update_attempt(cfg, "1.10.15", now=1000.0 + 1801))  # jendela lewat
        self.assertFalse(should_skip_update_attempt(cfg, "1.10.16", now=1100.0))  # versi lain

    def test_payload_update_pakai_url_github_tanpa_file_server(self):
        # v1.11.16: server tidak lagi menyajikan file - payload menunjuk langsung ke
        # GitHub dan pencocokan cukup nomor versi (sha256 kosong; client memverifikasi
        # sendiri hash resmi dari GitHub API).
        import json as _json
        from server.server_core import RemoteServerEngine
        engine = RemoteServerEngine()
        captured = []
        engine._broadcast = lambda msg: captured.append(msg)
        engine.broadcast_update("1.11.16")
        self.assertEqual(len(captured), 1)
        payload = _json.loads(captured[0])["payload"]
        self.assertEqual(payload["version"], "1.11.16")
        self.assertEqual(payload["download_url"], payload["github_url"])
        self.assertTrue(payload["download_url"].endswith("/v1.11.16/ClientAgent.exe"))
        self.assertEqual(payload["sha256"], "")

    def test_updater_exe_selalu_disegarkan_dari_bundle(self):
        # Updater.exe terpasang yang basi WAJIB ditimpa salinan bundle aplikasi berjalan.
        import sys as _sys
        from unittest import mock
        import client.updater as cu
        with tempfile.TemporaryDirectory() as td:
            appdata = os.path.join(td, "AppData")
            inst_dir = os.path.join(appdata, "RemotePCWebMonitor")
            os.makedirs(inst_dir)
            inst = os.path.join(inst_dir, "Updater.exe")
            with open(inst, "wb") as f:
                f.write(b"OLD-UPDATER")
            bundle_dir = os.path.join(td, "bundle")
            os.makedirs(os.path.join(bundle_dir, "assets"))
            with open(os.path.join(bundle_dir, "assets", "Updater.exe"), "wb") as f:
                f.write(b"NEW-UPDATER")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": appdata}), \
                 mock.patch.object(_sys, "frozen", True, create=True), \
                 mock.patch.object(_sys, "_MEIPASS", bundle_dir, create=True):
                path = cu.get_updater_exe_path()
            self.assertEqual(path, inst)
            with open(inst, "rb") as f:
                self.assertEqual(f.read(), b"NEW-UPDATER")

    def test_ensure_client_exe_stale_vs_matching(self):
        import hashlib as _hl
        import server.github_updater as gh
        from server.server_core import RemoteServerEngine
        with tempfile.TemporaryDirectory() as td:
            appdata = os.path.join(td, "AppData")
            os.makedirs(appdata)
            local_file = os.path.join(td, "ClientAgent.exe")
            with open(local_file, "wb") as f:
                f.write(b"OLD")
            info = {
                "latest_version": "1.10.15",
                "client_asset_url": "https://example.invalid/ClientAgent.exe",
                "client_asset_sha256": _hl.sha256(b"NEW").hexdigest(),
            }

            def fake_download(url, dest, cb=None, expected_sha256=""):
                with open(dest, "wb") as f:
                    f.write(b"NEW")
                return True

            orig_find = RemoteServerEngine.find_client_exe_path
            orig_check = gh.check_github_update
            orig_dl = gh.download_file_with_progress
            orig_env = os.environ.get("LOCALAPPDATA")
            RemoteServerEngine.find_client_exe_path = staticmethod(lambda: local_file)
            gh.check_github_update = lambda: dict(info)
            gh.download_file_with_progress = fake_download
            os.environ["LOCALAPPDATA"] = appdata
            try:
                # File lokal basi -> diunduh ulang dari GitHub
                res = gh.ensure_client_exe_available()
                self.assertEqual(res["source"], "github")
                with open(res["path"], "rb") as f:
                    self.assertEqual(f.read(), b"NEW")
                # File lokal cocok dgn rilis -> dipakai langsung, tanpa unduh
                with open(local_file, "wb") as f:
                    f.write(b"NEW")
                gh.download_file_with_progress = lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh unduh"))
                res2 = gh.ensure_client_exe_available()
                self.assertEqual(res2["source"], "local")
                self.assertEqual(res2["path"], local_file)
            finally:
                RemoteServerEngine.find_client_exe_path = orig_find
                gh.check_github_update = orig_check
                gh.download_file_with_progress = orig_dl
                if orig_env is None:
                    os.environ.pop("LOCALAPPDATA", None)
                else:
                    os.environ["LOCALAPPDATA"] = orig_env


class TestClientUpdateServerWay(unittest.TestCase):
    """v1.10.16: update client disamakan dengan cara server agar tidak failed."""

    def test_fetch_client_digest(self):
        import io, json as _json
        from unittest import mock
        import client.updater as cu

        payload = _json.dumps({"assets": [
            {"name": "ClientAgent.exe", "digest": "sha256:DEADbeef"}
        ]}).encode("utf-8")

        class _Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return payload

        with mock.patch.object(cu.urllib.request, "urlopen", return_value=_Resp()):
            self.assertEqual(cu.fetch_client_digest("1.10.16"), "deadbeef")
        with mock.patch.object(cu.urllib.request, "urlopen", side_effect=OSError("offline")):
            self.assertEqual(cu.fetch_client_digest("1.10.16"), "")

    def test_no_cross_source_resume_mixing(self):
        # Sumber pertama gagal & meninggalkan file sisa; sumber kedua WAJIB mulai bersih.
        from unittest import mock
        import client.updater as cu
        with tempfile.TemporaryDirectory() as td:
            seen = {}

            def fake_download(url, dest, cb, sha=""):
                seen.setdefault("exists_at_start", []).append(os.path.exists(dest))
                with open(dest, "wb") as f:
                    f.write(b"PARTIAL")
                return False

            with mock.patch.dict(os.environ, {"TEMP": td}), \
                 mock.patch.object(cu, "_download_with_retries", side_effect=fake_download), \
                 mock.patch.object(cu, "fetch_client_digest", return_value=""):
                ok = cu.perform_auto_update(
                    "http://server/ClientAgent.exe", None,
                    version="1.10.16", expected_sha256="x",
                    github_url="https://github/ClientAgent.exe"
                )
            self.assertFalse(ok)
            self.assertEqual(seen["exists_at_start"], [False, False])


class TestCheckUpdateRetry(unittest.TestCase):
    """v1.11.18: pemeriksaan update server tahan gangguan DNS sesaat (Errno 11001)."""

    def test_check_github_update_retries(self):
        from unittest import mock
        import server.github_updater as gh
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                return {"error": "Gagal memeriksa pembaruan: <urlopen error [Errno 11001] getaddrinfo failed>", "latest_version": "1.11.18"}
            return {"error": None, "latest_version": "1.11.18"}

        with mock.patch.object(gh, "_check_github_update_once", side_effect=flaky), \
             mock.patch.object(gh.time, "sleep", lambda s: None):
            res = gh.check_github_update()
        self.assertIsNone(res["error"])
        self.assertEqual(calls["n"], 3)


class TestMachineWideClient(unittest.TestCase):
    """v1.12.0: client jalan di semua user PC (config mesin + sesi per user)."""

    def test_session_client_id_per_user(self):
        from client.config import session_client_id
        self.assertEqual(session_client_id("abc123", "Budi Santoso"), "abc123__budi-santoso")
        self.assertEqual(session_client_id("abc123", ""), "abc123")

    def test_machine_config_merges_and_token_not_copied_to_user(self):
        import json as _json
        from unittest import mock
        import client.config as cc
        with tempfile.TemporaryDirectory() as td:
            program_data = os.path.join(td, "ProgramData")
            local_app = os.path.join(td, "LocalAppData")
            machine_dir = os.path.join(program_data, "RemotePCWebMonitor")
            os.makedirs(machine_dir)
            with open(os.path.join(machine_dir, "machine_config.json"), "w") as f:
                _json.dump({"client_id": "pcbase1",
                            "server_ip": "wss://hub.example/client?token=RAHASIA",
                            "server_port": 8765}, f)
            env = {"PROGRAMDATA": program_data, "LOCALAPPDATA": local_app,
                   "USERNAME": "santri1"}
            with mock.patch.dict(os.environ, env):
                cfg = cc.load_client_config()
                self.assertTrue(cfg["machine_wide"])
                self.assertEqual(cfg["client_id_base"], "pcbase1")
                self.assertEqual(cfg["client_id"], "pcbase1__santri1")
                self.assertEqual(cfg["username"], "santri1")
                self.assertIn("token=RAHASIA", cfg["server_ip"])
                cfg["cached_rules"] = ["youtube"]
                self.assertTrue(cc.save_client_config(cfg))
                with open(cc.get_config_file()) as f:
                    user_raw = f.read()
                # Token/alamat bersama tidak disalin ke file per-user.
                self.assertNotIn("RAHASIA", user_raw)
                self.assertNotIn("server_ip", user_raw)
                self.assertIn("youtube", user_raw)

    def test_legacy_per_user_config_still_works(self):
        import json as _json
        from unittest import mock
        import client.config as cc
        with tempfile.TemporaryDirectory() as td:
            local_app = os.path.join(td, "LocalAppData")
            user_dir = os.path.join(local_app, "RemotePCWebMonitor")
            os.makedirs(user_dir)
            with open(os.path.join(user_dir, "client_config.json"), "w") as f:
                _json.dump({"client_id": "lama123", "server_ip": "192.168.1.10",
                            "server_port": 8765, "cached_rules": []}, f)
            env = {"PROGRAMDATA": os.path.join(td, "ProgramData"),
                   "LOCALAPPDATA": local_app, "USERNAME": "budi"}
            with mock.patch.dict(os.environ, env):
                cfg = cc.load_client_config()
                self.assertFalse(cfg["machine_wide"])
                self.assertEqual(cfg["client_id"], "lama123")
                self.assertEqual(cfg["server_ip"], "192.168.1.10")

    def test_installer_machine_wide_markers(self):
        # Bukti jalur semua-user ada di installer/autostart/updater (tidak bisa
        # dijalankan di Linux, jadi yang diuji kontrak kodenya).
        def read(rel):
            with open(os.path.join(BASE_DIR, rel), encoding="utf-8") as f:
                return f.read()
        installer = read("installer/setup_client_gui.py")
        self.assertIn("HKEY_LOCAL_MACHINE", installer)
        self.assertIn("machine_config.json", installer)
        self.assertIn("RemotePCWebMonitorUpdate", installer)
        self.assertIn("get_machine_install_dir", installer)
        autostart = read("client/autostart.py")
        self.assertIn("is_machine_autostart_enabled", autostart)
        updater_cs = read("updater_source/Updater.cs")
        self.assertIn("--apply-request", updater_cs)
        self.assertIn("OfficialClientDigest", updater_cs)
        with open(os.path.join(BASE_DIR, "Setup_Client.spec"), encoding="utf-8") as f:
            self.assertIn("uac_admin=True", f.read())

    def test_dashboard_muse_cards_grouped_by_pc(self):
        from server.web_dashboard import DASHBOARD_HTML
        self.assertIn("pc-card", DASHBOARD_HTML)
        self.assertIn("function pcGroups()", DASHBOARD_HTML)
        self.assertIn("sessionHtml", DASHBOARD_HTML)
        self.assertIn("prefers-color-scheme:dark", DASHBOARD_HTML)
        # Semua aksi lama tetap ada.
        for marker in ("request_links", "force_close", "update_client",
                       "set_client_rules", "banner_all", "push_all_rules"):
            self.assertIn(marker, DASHBOARD_HTML)


def run_all_tests() -> bool:
    """Menjalankan seluruh suite pengujian dan mengembalikan status keberhasilan."""
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return result.wasSuccessful()


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)

