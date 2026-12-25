"""Modul Client Auto-Updater: Mengunduh dan menimpa executable secara senyap di Windows."""
import os
import sys
import time
import urllib.request
import subprocess
from typing import Callable, Optional

# Alasan kegagalan unduhan terakhir (diisi download_file_with_progress, dibaca perform_auto_update)
LAST_DOWNLOAD_ERROR = ""

def get_target_exe_path() -> str:
    """Path ClientAgent.exe yang harus ditimpa saat update.

    PRIORITAS UTAMA: executable yang SEDANG BERJALAN (sys.executable pada build beku).
    Dulu file di AppData selalu didahulukan - bila di PC ada DUA salinan aplikasi,
    update menimpa salinan yang salah (yang tidak pernah dijalankan), sementara salinan
    yang hidup & terdaftar autostart tetap versi lama selamanya: update berputar (loop),
    versi tidak pernah naik. Itu yang terjadi di lapangan (client mentok v1.6.7).
    """
    if getattr(sys, 'frozen', False):
        return sys.executable

    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
    installed = os.path.join(local_app_data, "RemotePCWebMonitor", "ClientAgent.exe")
    if os.path.exists(installed):
        return installed

    dist_exe = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "dist", "ClientAgent.exe"))
    return dist_exe

def _append_update_log(message: str):
    """Catat kejadian update ke file log lokal agar penyebab gagal bisa diperiksa belakangan."""
    try:
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
        log_dir = os.path.join(local_app_data, "RemotePCWebMonitor")
        os.makedirs(log_dir, exist_ok=True)
        import datetime
        with open(os.path.join(log_dir, "client_update.log"), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now()}] {message}\n")
    except Exception:
        pass

def download_file_with_progress(
    url: str,
    destination: str,
    on_progress: Optional[Callable[[int, int], None]] = None
) -> bool:
    """Mengunduh file dari URL HTTP server lokal dengan indikator progres.

    Bila file tujuan sudah berisi sebagian (sisa percobaan sebelumnya), unduhan
    DILANJUTKAN dari posisi itu lewat header Range - bukan diulang dari nol.
    File sebagian TIDAK dihapus saat gagal, supaya percobaan berikutnya bisa resume.
    """
    global LAST_DOWNLOAD_ERROR
    LAST_DOWNLOAD_ERROR = ""

    existing = os.path.getsize(destination) if os.path.exists(destination) else 0
    headers = {"User-Agent": "RemoteWebMonitor-Updater/1.0"}
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as response:
            status = getattr(response, "status", 200)
            if existing > 0 and status == 206:
                mode = "ab"
                downloaded = existing
                total_size = 0
                content_range = response.headers.get("Content-Range", "")
                try:
                    total_size = int(content_range.split("/")[-1])
                except Exception:
                    total_size = existing + int(response.headers.get("Content-Length", 0) or 0)
            else:
                mode = "wb"
                downloaded = 0
                total_size = int(response.headers.get("Content-Length", 0) or 0)

            with open(destination, mode) as out_file:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    out_file.write(chunk)
                    downloaded += len(chunk)
                    if on_progress:
                        on_progress(downloaded, total_size)

        # Koneksi tertutup rapi tapi isi belum lengkap = putus di tengah jalan
        if total_size and downloaded < total_size:
            LAST_DOWNLOAD_ERROR = f"Unduhan terputus di tengah jalan ({downloaded} dari {total_size} byte)."
            return False

        # Validasi file hasil unduhan
        if not os.path.exists(destination) or os.path.getsize(destination) < 1024 * 1024:
            LAST_DOWNLOAD_ERROR = "File hasil unduhan terlalu kecil / tidak lengkap."
            if os.path.exists(destination):
                os.remove(destination)
            return False

        # Cek header executable Windows (MZ)
        with open(destination, "rb") as f:
            header = f.read(2)
            if header != b"MZ":
                LAST_DOWNLOAD_ERROR = "File hasil unduhan bukan executable Windows (header MZ tidak ditemukan)."
                os.remove(destination)
                return False

        return True
    except Exception as e:
        LAST_DOWNLOAD_ERROR = f"{type(e).__name__}: {e}"
        print(f"[UPDATER] Gagal mengunduh file: {e}")
        return False

def get_updater_exe_path() -> str:
    """Mendapatkan path ke executable Updater.exe mandiri.

    Salinan terpasang di AppData SELALU disegarkan dari bundle aplikasi yang sedang
    berjalan. Dulu salinan lama selalu menang bila sudah ada - akibatnya perbaikan
    Updater.exe (tunggu bootloader, alihkan folder Temp, luncurkan via explorer)
    tidak pernah sampai ke PC client yang sudah lama terpasang.
    """
    import shutil
    # Instalasi semua-user: Updater.exe resmi di samping ClientAgent.exe
    # (Program Files, dijalankan tugas SYSTEM). Jangan diganti dari bundle.
    if getattr(sys, "frozen", False):
        beside = os.path.join(os.path.dirname(sys.executable), "Updater.exe")
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        if os.path.abspath(sys.executable).lower().startswith(os.path.abspath(program_files).lower()) \
                and os.path.exists(beside):
            return beside
    app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    inst_updater = os.path.join(app_data, "RemotePCWebMonitor", "Updater.exe")

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_updater = os.path.join(sys._MEIPASS, "assets", "Updater.exe")
        if os.path.exists(bundle_updater):
            try:
                os.makedirs(os.path.dirname(inst_updater), exist_ok=True)
                shutil.copy2(bundle_updater, inst_updater)
                return inst_updater
            except Exception:
                if os.path.exists(inst_updater):
                    return inst_updater
                return bundle_updater

    if os.path.exists(inst_updater):
        return inst_updater

    local_updater = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets", "Updater.exe"))
    if os.path.exists(local_updater):
        return local_updater

    return inst_updater

def run_detached_updater_batch(new_exe_path: str, target_exe_path: str) -> bool:
    """Menjalankan Updater.exe mandiri untuk menimpa file lama dan merestart client ke tray secara bersih."""
    updater_bin = get_updater_exe_path()
    current_pid = str(os.getpid())
    # Pada build beku (PyInstaller onefile), proses induk adalah bootloader yang akan
    # membersihkan folder _MEI lama setelah proses ini mati. Ikut sertakan PID-nya agar
    # Updater.exe menunggu pembersihan itu selesai sebelum menjalankan exe baru.
    if getattr(sys, "frozen", False):
        try:
            parent_pid = os.getppid()
            if parent_pid and parent_pid != os.getpid():
                current_pid = f"{os.getpid()},{parent_pid}"
        except Exception:
            pass

    try:
        CREATE_NO_WINDOW = 0x08000000
        subprocess.Popen(
            [updater_bin, current_pid, new_exe_path, target_exe_path, "--minimized"],
            creationflags=CREATE_NO_WINDOW,
            close_fds=True
        )
        return True
    except Exception as e:
        print(f"[UPDATER] Gagal menjalankan Updater.exe: {e}")
        return False

def cleanup_leftover_folders(temp_dir: str = None, current_mei: str = None) -> dict:
    """Hapus folder sisa PyInstaller (_MEI*) dan file unduhan update sisa di folder Temp.

    Folder _MEI milik proses yang SEDANG berjalan tidak disentuh (masih dipakai).
    Mengembalikan dict: mei_deleted, mei_failed, files_deleted.
    """
    import glob
    import shutil

    if temp_dir is None:
        temp_dir = os.environ.get("TEMP", os.path.expanduser(r"~\AppData\Local\Temp"))
    if current_mei is None and getattr(sys, "frozen", False):
        current_mei = getattr(sys, "_MEIPASS", None)
    current_norm = os.path.normpath(current_mei) if current_mei else None

    result = {"mei_deleted": 0, "mei_failed": 0, "files_deleted": 0}

    for path in glob.glob(os.path.join(temp_dir, "_MEI*")):
        if not os.path.isdir(path):
            continue
        if current_norm and os.path.normpath(path) == current_norm:
            continue
        try:
            shutil.rmtree(path)
            result["mei_deleted"] += 1
        except Exception:
            result["mei_failed"] += 1

    for path in glob.glob(os.path.join(temp_dir, "ClientAgent_update_*.exe")):
        try:
            os.remove(path)
            result["files_deleted"] += 1
        except Exception:
            pass

    return result

UPDATE_ATTEMPT_WINDOW = 1800  # 30 menit: jendela deteksi update berputar (loop)

def should_skip_update_attempt(config: dict, target_ver: str, now: float = None) -> bool:
    """True bila versi target yang sama BARU SAJA dicoba dipasang tetapi versi aplikasi tidak naik.

    Itu indikasi file update yang diterima salah versi/rusak: mencoba lagi hanya akan
    berputar (unduh -> pasang -> restart -> versi tetap -> unduh lagi). Lebih baik berhenti
    dan melapor, daripada loop tanpa henti.
    """
    if now is None:
        now = time.time()
    attempt = (config or {}).get("last_update_attempt") or {}
    if attempt.get("version") != target_ver:
        return False
    try:
        last_time = float(attempt.get("time", 0) or 0)
    except Exception:
        last_time = 0
    return (now - last_time) < UPDATE_ATTEMPT_WINDOW

def mark_update_attempt(config: dict, target_ver: str, now: float = None):
    """Catat bahwa pemasangan versi target sedang dicoba (untuk deteksi loop di penawaran berikutnya)."""
    if now is None:
        now = time.time()
    config["last_update_attempt"] = {"version": target_ver, "time": now}

GITHUB_REPO = "wandiapriliyandi/remoteweb"

def client_download_url(version: str) -> str:
    """URL unduhan ClientAgent.exe sebuah versi dari GitHub Releases."""
    return f"https://github.com/{GITHUB_REPO}/releases/download/v{version}/ClientAgent.exe"

def _parse_latest_tag(final_url: str) -> str:
    """Ambil nomor versi dari URL akhir redirect github.com/<repo>/releases/latest."""
    return (final_url or "").rstrip("/").split("/")[-1].lstrip("v").strip()

def _parse_client_digest(data: dict) -> str:
    """Ambil hash SHA-256 resmi aset ClientAgent.exe dari data rilis GitHub API (field 'digest')."""
    for asset in (data or {}).get("assets", []) or []:
        if (asset.get("name") or "").lower() == "clientagent.exe":
            digest = (asset.get("digest") or "").strip()
            if digest.startswith("sha256:"):
                return digest.split(":", 1)[1].lower()
    return ""

def check_latest_client_release() -> dict:
    """Periksa rilis client terbaru di GitHub (untuk tombol Cek Update di aplikasi client, seperti di server).

    Mengembalikan dict: has_update, latest_version, download_url, sha256, error.
    """
    import json
    from shared.protocol import APP_VERSION, is_newer_version

    result = {"has_update": False, "latest_version": APP_VERSION, "download_url": "", "sha256": "", "error": None}
    try:
        req = urllib.request.Request(
            f"https://github.com/{GITHUB_REPO}/releases/latest",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            tag = _parse_latest_tag(response.geturl())
        if not tag:
            result["error"] = "Tidak bisa membaca versi terbaru dari GitHub."
            return result
        result["latest_version"] = tag
        result["download_url"] = client_download_url(tag)
        result["has_update"] = is_newer_version(tag, APP_VERSION)

        # Hash resmi untuk verifikasi unduhan (best-effort; kosong = verifikasi dilewati)
        try:
            req2 = urllib.request.Request(
                f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/v{tag}",
                headers={
                    "User-Agent": "RemoteWebMonitor-Client-Updater/1.0",
                    "Accept": "application/vnd.github.v3+json"
                }
            )
            with urllib.request.urlopen(req2, timeout=10) as response:
                result["sha256"] = _parse_client_digest(json.loads(response.read().decode("utf-8")))
        except Exception:
            pass
    except Exception as e:
        result["error"] = f"Gagal memeriksa update: {e}"
    return result

def fetch_client_digest(version: str) -> str:
    """Hash SHA-256 resmi ClientAgent.exe sebuah versi, diambil SENDIRI dari GitHub API.

    Ini cara yang sama seperti update server: aplikasi mengambil hash resmi langsung
    dari GitHub untuk versinya, bukan percaya begitu saja pada hash kiriman server.
    """
    import json
    try:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/v{version}",
            headers={
                "User-Agent": "RemoteWebMonitor-Client-Updater/1.0",
                "Accept": "application/vnd.github.v3+json"
            }
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            return _parse_client_digest(json.loads(response.read().decode("utf-8")))
    except Exception:
        return ""

def file_sha256(path: str) -> str:
    """Hitung SHA-256 sebuah file (untuk verifikasi keutuhan hasil unduhan)."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _download_with_retries(
    url: str,
    destination: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
    expected_sha256: str = "",
    attempts: int = 3
) -> bool:
    """Unduh dari SATU sumber dengan beberapa percobaan (resume antarpercobaan) + verifikasi SHA-256."""
    for attempt in range(1, attempts + 1):
        ok = download_file_with_progress(url, destination, on_progress)
        if ok and expected_sha256:
            # Verifikasi keutuhan: file terpotong/rusak di jalan pasti berbeda hash-nya.
            # File seperti itu DITOLAK dan dihapus - jangan sampai terpasang lalu gagal jalan.
            try:
                actual = file_sha256(destination)
            except Exception:
                actual = ""
            if actual.lower() != expected_sha256.lower():
                globals()["LAST_DOWNLOAD_ERROR"] = (
                    "File update tidak utuh (SHA-256 tidak cocok) - unduhan ditolak."
                )
                try:
                    os.remove(destination)
                except Exception:
                    pass
                ok = False
        if ok:
            return True
        _append_update_log(f"Percobaan unduh ke-{attempt} dari {url} gagal: {LAST_DOWNLOAD_ERROR}")
        if attempt < attempts:
            time.sleep(2)
    return False

def cleanup_other_copies(target_path: str):
    """Bersihkan salinan ClientAgent.exe LAIN selain target update + sisa file .old_* di sebelah target.

    Update harus bersih dari yang lama: dua salinan aplikasi yang hidup berdampingan
    membuat shortcut/autostart menjalankan salinan basi sementara update menimpa salinan
    satunya - versi tidak pernah naik. Fungsi ini menghapus salinan duplikat di lokasi
    pemasangan resmi (AppData) bila target update berada di tempat lain.
    """
    try:
        target_abs = os.path.abspath(target_path)
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
        canonical = os.path.join(local_app_data, "RemotePCWebMonitor", "ClientAgent.exe")
        if os.path.exists(canonical) and os.path.abspath(canonical) != target_abs:
            try:
                os.remove(canonical)
            except Exception:
                try:
                    os.rename(canonical, canonical + f".old_{int(time.time())}")
                except Exception:
                    pass
        folder = os.path.dirname(target_abs)
        base = os.path.basename(target_abs)
        if folder and os.path.isdir(folder):
            for name in os.listdir(folder):
                if name.startswith(base + ".old_"):
                    try:
                        os.remove(os.path.join(folder, name))
                    except Exception:
                        pass
    except Exception:
        pass


UPDATE_TASK_NAME = "RemotePCWebMonitorUpdate"


def is_machine_install(target_exe_path: str) -> bool:
    """True bila ClientAgent terpasang level mesin di Program Files
    (user biasa tidak bisa menimpa file-nya sendiri saat update)."""
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    try:
        return os.path.abspath(target_exe_path).lower().startswith(
            os.path.abspath(program_files).lower() + os.sep
        )
    except Exception:
        return False


def _done_flag_path() -> str:
    import re
    from client.config import get_update_dir, current_username
    user = re.sub(r"[^a-z0-9_-]+", "-", current_username().lower()).strip("-") or "user"
    return os.path.join(get_update_dir(), f"done_{user}.json")


def request_machine_update(new_exe_path: str, target_exe_path: str, version: str,
                           timeout: float = 90.0) -> bool:
    """Minta tugas terjadwal SYSTEM memasang update ke Program Files.

    Client user biasa hanya menulis permintaan di folder update bersama;
    Updater.exe (SYSTEM) memverifikasi ulang SHA-256 file baru terhadap
    digest resmi rilis GitHub sebelum menimpa ClientAgent.exe. Client ini
    tetap hidup menunggu penanda selesai, lalu meluncurkan versi baru.
    """
    import json
    try:
        from client.config import get_update_dir, current_username
        update_dir = get_update_dir()
        os.makedirs(update_dir, exist_ok=True)
        done_flag = _done_flag_path()
        try:
            os.remove(done_flag)
        except Exception:
            pass
        request = {
            "version": version,
            "new_file": os.path.abspath(new_exe_path),
            "target_file": os.path.abspath(target_exe_path),
            "username": current_username(),
            "requested_at": time.time(),
        }
        with open(os.path.join(update_dir, "request.json"), "w", encoding="utf-8") as f:
            json.dump(request, f)
        run = subprocess.run(
            ["schtasks", "/run", "/tn", UPDATE_TASK_NAME],
            capture_output=True, creationflags=0x08000000, timeout=30,
        )
        if run.returncode != 0:
            _append_update_log(
                "Tugas update SYSTEM tidak bisa dijalankan "
                f"(schtasks kode {run.returncode}); update level mesin gagal. "
                "Pasang ulang Setup Client sebagai admin untuk memperbaikinya."
            )
            return False
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with open(done_flag, "r", encoding="utf-8") as f:
                    done = json.load(f)
                if str(done.get("version", "")) == str(version):
                    return bool(done.get("ok"))
            except Exception:
                pass
            time.sleep(1.0)
        _append_update_log("Update level mesin tidak selesai dalam batas waktu; client lama tetap jalan.")
        return False
    except Exception as e:
        _append_update_log(f"Update level mesin gagal: {type(e).__name__}: {e}")
        return False


def perform_auto_update(
    download_url: str,
    on_status: Optional[Callable[..., None]] = None,
    version: str = "",
    expected_sha256: str = "",
    github_url: str = ""
) -> bool:
    """Alur lengkap: unduh file baru, verifikasi, jalankan Updater, lalu exit.

    Urutan sumber unduhan: (1) GitHub Releases langsung (bila server menyertakan
    github_url) - cepat & stabil dari CDN; (2) fallback file dari server via LAN.
    Isi kedua sumber sama (versi sama), jadi sisa unduhan sumber pertama bisa
    dilanjutkan (resume) dari sumber kedua.
    """
    target_exe = get_target_exe_path()
    temp_dir = os.environ.get("TEMP", os.path.expanduser(r"~\AppData\Local\Temp"))
    # Nama file temp memuat versi agar sisa unduhan versi lain tidak tercampur
    new_exe = os.path.join(temp_dir, f"ClientAgent_update_{version or 'baru'}.exe")

    if on_status:
        on_status("downloading", 0)

    def _progress_cb(downloaded: int, total: int):
        percent = int((downloaded / total) * 100) if total > 0 else 0
        if on_status:
            on_status("downloading", percent)

    # Samakan dengan cara update server: bila file diambil dari GitHub, hash resmi
    # diambil sendiri dari GitHub API untuk versi tujuan (bukan hanya percaya kiriman server).
    if github_url and version:
        official_sha = fetch_client_digest(version)
        if official_sha:
            expected_sha256 = official_sha

    sources = [u for u in (github_url, download_url) if u]
    success = False
    for src in sources:
        if _download_with_retries(src, new_exe, _progress_cb, expected_sha256):
            success = True
            break
        _append_update_log(f"Sumber unduhan {src} gagal total: {LAST_DOWNLOAD_ERROR}")
        # JANGAN campur sisa unduhan antar sumber: isi file dari GitHub & dari server LAN
        # bisa berbeda (file server basi) - melanjutkan (resume) silang sumber merusak file
        # dan membuat verifikasi gagal. Sumber berikutnya selalu mulai dari bersih.
        try:
            if os.path.exists(new_exe):
                os.remove(new_exe)
        except Exception:
            pass

    if not success:
        _append_update_log(f"Update ke versi {version or '?'} GAGAL total: {LAST_DOWNLOAD_ERROR}")
        if on_status:
            try:
                on_status("failed", 0, LAST_DOWNLOAD_ERROR)
            except TypeError:
                on_status("failed", 0)
        return False

    if on_status:
        on_status("installing", 100)

    # Update harus bersih dari yang lama: hapus salinan duplikat & sisa .old_* sebelum menimpa
    cleanup_other_copies(target_exe)

    # Instalasi semua-user (Program Files): user biasa tidak bisa menimpa
    # exe sendiri, jadi pemasangan dilakukan tugas SYSTEM terverifikasi hash.
    if is_machine_install(target_exe):
        if request_machine_update(new_exe, target_exe, version):
            try:
                subprocess.Popen([target_exe, "--minimized"], cwd=os.path.dirname(target_exe))
            except Exception:
                pass
            time.sleep(0.5)
            os._exit(0)
            return True
        if on_status:
            try:
                on_status("failed", 0, "Update level mesin gagal; jalankan Setup Client sebagai admin.")
            except TypeError:
                on_status("failed", 0)
        return False

    # Jalankan script batch detached
    if run_detached_updater_batch(new_exe, target_exe):
        time.sleep(0.5)
        # Hentikan proses client saat ini
        os._exit(0)
        return True

    if on_status:
        try:
            on_status("failed", 0, "Gagal menjalankan Updater.exe penimpa file.")
        except TypeError:
            on_status("failed", 0)
    return False
