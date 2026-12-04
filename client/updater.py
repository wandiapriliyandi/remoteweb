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
    """Mendapatkan path file ClientAgent.exe resmi di AppData atau executable aktif."""
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
    installed = os.path.join(local_app_data, "RemotePCWebMonitor", "ClientAgent.exe")
    if os.path.exists(installed):
        return installed

    if getattr(sys, 'frozen', False):
        return sys.executable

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
    """Mendapatkan path ke executable Updater.exe mandiri."""
    import shutil
    app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    inst_updater = os.path.join(app_data, "RemotePCWebMonitor", "Updater.exe")
    if os.path.exists(inst_updater):
        return inst_updater

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_updater = os.path.join(sys._MEIPASS, "assets", "Updater.exe")
        if os.path.exists(bundle_updater):
            try:
                os.makedirs(os.path.dirname(inst_updater), exist_ok=True)
                shutil.copy2(bundle_updater, inst_updater)
                return inst_updater
            except Exception:
                return bundle_updater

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

    sources = [u for u in (github_url, download_url) if u]
    success = False
    for src in sources:
        if _download_with_retries(src, new_exe, _progress_cb, expected_sha256):
            success = True
            break
        _append_update_log(f"Sumber unduhan {src} gagal total: {LAST_DOWNLOAD_ERROR}")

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
