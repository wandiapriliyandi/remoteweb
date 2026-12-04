"""Modul GitHub Updater untuk Server Admin.
Memeriksa versi rilis terbaru di GitHub Releases dan memperbarui file executable ServerAdmin.exe secara otomatis.
"""
import os
import re
import sys
import time
import json
import hashlib
import urllib.request
import subprocess
from typing import Callable, Optional, Dict, Any

from shared.protocol import APP_VERSION, is_newer_version

GITHUB_REPO = "wandiapriliyandi/remoteweb"
GITHUB_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

def _file_sha256(path: str) -> str:
    """Hitung SHA-256 sebuah file (untuk verifikasi keutuhan hasil unduhan)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _parse_asset_digests(data: Dict[str, Any]) -> Dict[str, str]:
    """Petakan nama aset rilis (huruf kecil) -> hash SHA-256 resmi dari GitHub API (field 'digest')."""
    digests: Dict[str, str] = {}
    for asset in data.get("assets", []) or []:
        name = (asset.get("name") or "").lower()
        digest = (asset.get("digest") or "").strip()
        if name and digest.startswith("sha256:"):
            digests[name] = digest.split(":", 1)[1].lower()
    return digests

def fetch_release_digests(tag: str) -> Dict[str, str]:
    """Ambil hash SHA-256 resmi semua aset sebuah rilis dari GitHub API. {} bila gagal (verifikasi dilewati)."""
    try:
        tag = tag.strip()
        if not tag.startswith("v"):
            tag = f"v{tag}"
        req = urllib.request.Request(
            f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/{tag}",
            headers={
                "User-Agent": "RemoteWebMonitor-Server-Updater/1.0",
                "Accept": "application/vnd.github.v3+json"
            }
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
        return _parse_asset_digests(data)
    except Exception:
        return {}

def get_server_exe_path() -> str:
    """Path ServerAdmin.exe yang harus ditimpa saat update: utamakan executable yang SEDANG BERJALAN.

    (Sama seperti client: mendahulukan file AppData bisa menimpa salinan yang salah
    bila ada dua salinan aplikasi di satu PC, dan versi tidak pernah naik.)
    """
    if getattr(sys, 'frozen', False):
        return sys.executable

    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
    installed = os.path.join(local_app_data, "RemotePCWebMonitor", "ServerAdmin.exe")
    if os.path.exists(installed):
        return installed

    dist_exe = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "dist", "ServerAdmin.exe"))
    return dist_exe

def check_github_update() -> Dict[str, Any]:
    """Periksa rilis terbaru di GitHub, dengan percobaan ulang untuk gangguan sesaat.

    Kegagalan DNS sesaat (mis. '[Errno 11001] getaddrinfo failed' saat WiFi sekolah
    berkedip) tidak boleh langsung menggagalkan pemeriksaan: coba hingga 3 kali
    dengan jeda, baru laporkan gagal.
    """
    result = _check_github_update_once()
    attempts = 1
    while result.get("error") and attempts < 3:
        time.sleep(2)
        result = _check_github_update_once()
        attempts += 1
    return result

def _check_github_update_once() -> Dict[str, Any]:
    """
    Mengecek rilis terbaru di GitHub tanpa batasan kuota (Rate-Limit Free)
    menggunakan redirect publik https://github.com/<repo>/releases/latest.
    """
    result = {
        "has_update": False,
        "latest_version": APP_VERSION,
        "current_version": APP_VERSION,
        "server_asset_url": None,
        "client_asset_url": None,
        "server_asset_sha256": "",
        "client_asset_sha256": "",
        "release_notes": "",
        "html_url": f"https://github.com/{GITHUB_REPO}/releases",
        "error": None
    }

    # 1. Metode Utama: Redirect publik (Bebas Rate-Limit 100%)
    try:
        latest_url = f"https://github.com/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(
            latest_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        )
        with urllib.request.urlopen(req, timeout=8) as response:
            final_url = response.geturl()
            tag_name = final_url.split("/")[-1].lstrip("v").strip()

        if tag_name:
            result["latest_version"] = tag_name
            result["html_url"] = final_url
            result["server_asset_url"] = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag_name}/ServerAdmin.exe"
            result["client_asset_url"] = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag_name}/ClientAgent.exe"

            if is_newer_version(tag_name, APP_VERSION):
                result["has_update"] = True
            return result
    except Exception as e_redirect:
        pass

    # 2. Metode Cadangan: GitHub REST API
    try:
        req = urllib.request.Request(
            GITHUB_API_URL,
            headers={
                "User-Agent": "RemoteWebMonitor-Server-Updater/1.0",
                "Accept": "application/vnd.github.v3+json"
            }
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))

        tag_name = data.get("tag_name", "").lstrip("v").strip()
        result["latest_version"] = tag_name
        result["release_notes"] = data.get("body", "")
        result["html_url"] = data.get("html_url", result["html_url"])

        assets = data.get("assets", [])
        for asset in assets:
            name = asset.get("name", "").lower()
            url = asset.get("browser_download_url")
            if name == "serveradmin.exe":
                result["server_asset_url"] = url
            elif name == "clientagent.exe":
                result["client_asset_url"] = url

        digests = _parse_asset_digests(data)
        result["server_asset_sha256"] = digests.get("serveradmin.exe", "")
        result["client_asset_sha256"] = digests.get("clientagent.exe", "")

        if not result["server_asset_url"]:
            result["server_asset_url"] = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag_name}/ServerAdmin.exe"

        if is_newer_version(tag_name, APP_VERSION):
            result["has_update"] = True

    except Exception as e:
        result["error"] = f"Gagal memeriksa pembaruan: {e}"

    return result

def get_client_cache_path() -> str:
    """Lokasi cache ClientAgent.exe hasil unduhan dari GitHub, di folder data aplikasi.

    Folder ini termasuk yang dicari RemoteServerEngine.find_client_exe_path(),
    jadi file hasil unduhan di sini langsung bisa disajikan HTTP update server lokal.
    """
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
    return os.path.join(local_app_data, "RemotePCWebMonitor", "ClientAgent.exe")

def ensure_client_exe_available(
    on_progress: Optional[Callable[[int, int], None]] = None
) -> Dict[str, Any]:
    """Pastikan file master ClientAgent.exe tersedia untuk disebarkan ke client.

    Urutan: (1) file lokal yang sudah ada (folder server / dist / AppData),
    (2) unduh dari GitHub Releases terbaru ke cache AppData.
    Mengembalikan dict: path (None bila gagal), version, source ("local"/"github"), error.
    """
    result: Dict[str, Any] = {"path": None, "version": APP_VERSION, "source": None, "error": None}

    # Impor lokal: server_core tidak mengimpor modul ini, jadi tidak ada siklus impor.
    from server.server_core import RemoteServerEngine

    info = check_github_update()
    version = info.get("latest_version") or APP_VERSION
    result["version"] = version

    # Hash resmi rilis terbaru: file master lokal WAJIB cocok dengan ini.
    # File sisa versi lama yang tidak pernah terverifikasi adalah penyebab update
    # client berputar (loop): server menyiarkan file lama sambil mengklaim versi baru.
    expected_client_sha = info.get("client_asset_sha256") or ""
    if not expected_client_sha:
        expected_client_sha = fetch_release_digests(version).get("clientagent.exe", "")

    local_path = RemoteServerEngine.find_client_exe_path()
    if local_path and os.path.exists(local_path):
        if not expected_client_sha:
            # Tidak ada hash pembanding (mis. internet mati): pakai file lokal apa adanya.
            result.update({"path": local_path, "source": "local"})
            return result
        try:
            local_sha = _file_sha256(local_path)
        except Exception:
            local_sha = ""
        if local_sha and local_sha.lower() == expected_client_sha.lower():
            result.update({"path": local_path, "source": "local"})
            return result
        # File lokal BASI / tidak cocok dengan rilis terbaru -> unduh ulang terverifikasi di bawah.

    download_url = info.get("client_asset_url")
    if not download_url:
        download_url = f"https://github.com/{GITHUB_REPO}/releases/download/v{version}/ClientAgent.exe"

    cache_path = get_client_cache_path()
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    except Exception as e:
        result["error"] = f"Gagal menyiapkan folder cache: {e}"
        return result

    if download_file_with_progress(download_url, cache_path, on_progress, expected_sha256=expected_client_sha):
        result.update({"path": cache_path, "version": version, "source": "github"})
    elif local_path and os.path.exists(local_path):
        result.update({
            "path": local_path, "source": "local",
            "error": "File master lokal tidak cocok dengan rilis terbaru dan unduhan penggantinya gagal; memakai file lokal apa adanya."
        })
    else:
        result["error"] = "Gagal mengunduh ClientAgent.exe dari GitHub Releases (atau file tidak lolos verifikasi keutuhan). Periksa koneksi internet PC server."
    return result

def download_file_with_progress(
    url: str,
    destination: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
    expected_sha256: str = ""
) -> bool:
    """Mengunduh file dari URL dengan callback progres + verifikasi keutuhan.

    File DITOLAK bila: ukurannya kurang dari Content-Length (terpotong di jalan),
    terlalu kecil, bukan executable Windows (MZ), atau SHA-256 tidak cocok dengan
    hash resmi (bila expected_sha256 diberikan).
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "RemoteWebMonitor-Server-Updater/1.0"})
        with urllib.request.urlopen(req, timeout=60) as response, open(destination, "wb") as out_file:
            total_size = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 64 * 1024

            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                out_file.write(chunk)
                downloaded += len(chunk)
                if on_progress:
                    on_progress(downloaded, total_size)

        # Unduhan terpotong: koneksi tertutup sebelum isi lengkap
        if total_size and downloaded < total_size:
            print(f"[GH_UPDATER] Unduhan terpotong: {downloaded} dari {total_size} byte.")
            if os.path.exists(destination):
                os.remove(destination)
            return False

        # Validasi file hasil unduhan
        if not os.path.exists(destination) or os.path.getsize(destination) < 1024 * 1024:
            if os.path.exists(destination):
                os.remove(destination)
            return False

        # Cek header executable Windows (MZ)
        with open(destination, "rb") as f:
            if f.read(2) != b"MZ":
                os.remove(destination)
                return False

        # Verifikasi SHA-256 terhadap hash resmi GitHub (bila tersedia)
        if expected_sha256:
            try:
                actual = _file_sha256(destination)
            except Exception:
                actual = ""
            if actual.lower() != expected_sha256.lower():
                print("[GH_UPDATER] SHA-256 tidak cocok - file unduhan ditolak.")
                os.remove(destination)
                return False

        return True
    except Exception as e:
        print(f"[GH_UPDATER] Gagal mengunduh file: {e}")
        if os.path.exists(destination):
            try:
                os.remove(destination)
            except Exception:
                pass
        return False

def get_updater_exe_path() -> str:
    """Mendapatkan path ke executable Updater.exe mandiri.

    Salinan terpasang di AppData SELALU disegarkan dari bundle aplikasi yang sedang
    berjalan (sama seperti client.updater.get_updater_exe_path).
    """
    import shutil
    app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    inst_updater = os.path.join(app_data, "RemotePCWebMonitor", "Updater.exe")

    # Segarkan salinan terpasang dari bundle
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

def run_server_detached_updater_batch(new_exe_path: str, target_exe_path: str) -> bool:
    """Menjalankan Updater.exe mandiri untuk menimpa file lama dan merestart server secara bersih."""
    updater_bin = get_updater_exe_path()
    current_pid = str(os.getpid())

    try:
        CREATE_NO_WINDOW = 0x08000000
        subprocess.Popen(
            [updater_bin, current_pid, new_exe_path, target_exe_path],
            creationflags=CREATE_NO_WINDOW,
            close_fds=True
        )
        return True
    except Exception as e:
        print(f"[GH_UPDATER] Gagal menjalankan Updater.exe: {e}")
        return False

def cleanup_other_server_copies(target_path: str):
    """Versi server dari client.updater.cleanup_other_copies: hapus salinan ServerAdmin.exe
    duplikat di lokasi resmi (AppData) bila target update di tempat lain + sisa .old_*."""
    try:
        target_abs = os.path.abspath(target_path)
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
        canonical = os.path.join(local_app_data, "RemotePCWebMonitor", "ServerAdmin.exe")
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

def perform_server_update(
    download_url: str,
    on_status: Optional[Callable[[str, int], None]] = None
) -> bool:
    """Alur lengkap: unduh file baru, verifikasi, jalankan batch runner, lalu keluar dari proses."""
    target_exe = get_server_exe_path()
    temp_dir = os.environ.get("TEMP", os.path.expanduser(r"~\AppData\Local\Temp"))
    new_exe = os.path.join(temp_dir, f"ServerAdmin_dl_{int(time.time())}.exe")

    if on_status:
        on_status("downloading", 0)

    def _progress_cb(downloaded: int, total: int):
        percent = int((downloaded / total) * 100) if total > 0 else 0
        if on_status:
            on_status("downloading", percent)

    # Ambil hash resmi aset ServerAdmin.exe dari GitHub API (berdasarkan tag di URL unduhan)
    expected_sha = ""
    m = re.search(r"/download/v([^/]+)/", download_url or "")
    if m:
        expected_sha = fetch_release_digests(m.group(1)).get("serveradmin.exe", "")

    success = False
    for attempt in range(1, 4):
        success = download_file_with_progress(download_url, new_exe, _progress_cb, expected_sha256=expected_sha)
        if success:
            break
        if attempt < 3:
            time.sleep(2)
    if not success:
        if on_status:
            on_status("failed", 0)
        return False

    if on_status:
        on_status("installing", 100)

    # Update harus bersih dari yang lama: hapus salinan duplikat & sisa .old_* sebelum menimpa
    cleanup_other_server_copies(target_exe)

    if run_server_detached_updater_batch(new_exe, target_exe):
        time.sleep(0.5)
        os._exit(0)
        return True

    if on_status:
        on_status("failed", 0)
    return False

