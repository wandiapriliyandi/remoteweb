"""Penyimpanan konfigurasi lokal untuk PC Client yang persisten.

Dua lapis sejak v1.12.0 (client jalan di SEMUA user PC, bukan hanya user
tempat instal):

- Konfigurasi MESIN di %ProgramData%\\RemotePCWebMonitor\\machine_config.json
  ditulis installer (admin): client_id dasar PC + alamat server/token.
  Dibaca semua user, hanya admin yang bisa mengubahnya.
- Keadaan per-USER di %LOCALAPPDATA%\\RemotePCWebMonitor\\client_config.json:
  cache aturan, pilihan auto-start lama, penanda percobaan update, dsb.

Instalasi lama per-user (tanpa machine_config.json) tetap jalan seperti
sebelumnya: semua konfigurasi dari file per-user.
"""
import getpass
import json
import os
import re
import sys
import uuid

APP_DIR_NAME = "RemotePCWebMonitor"
MACHINE_CONFIG_NAME = "machine_config.json"
USER_CONFIG_NAME = "client_config.json"

DEFAULT_RULES = [
    "youtube",
    "facebook",
    "instagram",
    "tiktok",
    "twitter",
    "roblox",
    "judi",
    "slot",
]


def get_machine_dir() -> str:
    """Folder data bersama satu PC (semua user): %ProgramData%\\RemotePCWebMonitor."""
    program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    return os.path.join(program_data, APP_DIR_NAME)


def get_machine_config_file() -> str:
    return os.path.join(get_machine_dir(), MACHINE_CONFIG_NAME)


def get_update_dir() -> str:
    """Folder permintaan update bersama; installer memberi hak ubah ke Users
    hanya di folder ini, agar client user biasa bisa meminta tugas SYSTEM
    memasang update ke Program Files (hash tetap diverifikasi Updater)."""
    return os.path.join(get_machine_dir(), "update")


def get_user_dir() -> str:
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    return os.path.join(local_app_data, APP_DIR_NAME)


def get_config_file() -> str:
    """Path file konfigurasi per-user di AppData Local (nama lama dipertahankan)."""
    app_dir = get_user_dir()
    try:
        os.makedirs(app_dir, exist_ok=True)
        return os.path.join(app_dir, USER_CONFIG_NAME)
    except Exception:
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base, USER_CONFIG_NAME)


def current_username() -> str:
    """Nama user Windows sesi ini (untuk identitas sesi di dashboard)."""
    name = (os.environ.get("USERNAME") or "").strip()
    if not name:
        try:
            name = (getpass.getuser() or "").strip()
        except Exception:
            name = ""
    return name


def session_client_id(base_client_id: str, username: str = "") -> str:
    """ID sesi = ID dasar PC + user, mis. 'abc123__budi'.

    Satu PC bisa punya beberapa sesi user sekaligus; tiap sesi client
    mendaftar sendiri ke hub, dashboard mengelompokkannya jadi satu kartu PC.
    """
    base = (base_client_id or "").strip()
    user = re.sub(r"[^a-z0-9_-]+", "-", (username or "").strip().lower()).strip("-")
    if not base:
        base = str(uuid.uuid4())[:12]
    return f"{base}__{user}" if user else base


def load_machine_config() -> dict:
    """Konfigurasi mesin ({} bila belum dipasang untuk semua user)."""
    try:
        with open(get_machine_config_file(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def is_machine_wide() -> bool:
    """True bila client dipasang untuk semua user (ada machine_config.json)."""
    return bool(load_machine_config().get("client_id"))


def save_machine_config(cfg: dict) -> bool:
    """Tulis konfigurasi mesin. Hanya berhasil sebagai admin (folder ProgramData
    hasil installer); user biasa menerima False dan konfigurasi tidak berubah."""
    try:
        os.makedirs(get_machine_dir(), exist_ok=True)
        data = {
            "client_id": cfg.get("client_id_base") or cfg.get("client_id") or str(uuid.uuid4())[:12],
            "server_ip": cfg.get("server_ip", "127.0.0.1"),
            "server_port": int(cfg.get("server_port", 8765)),
        }
        with open(get_machine_config_file(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception:
        return False


def _default_user_config() -> dict:
    return {
        "client_id": str(uuid.uuid4())[:12],
        "server_ip": "127.0.0.1",
        "server_port": 8765,
        "auto_minimize": True,
        "autostart_enabled": True,
        "cached_rules": list(DEFAULT_RULES),
    }


def load_client_config() -> dict:
    """Muat konfigurasi gabungan: keadaan per-user + (bila ada) konfigurasi mesin.

    Hasil memuat: client_id (ID sesi), client_id_base (ID PC), username,
    machine_wide (bool), server_ip/server_port dari mesin bila terpasang
    untuk semua user.
    """
    cfg_file = get_config_file()
    default_cfg = _default_user_config()
    cfg = dict(default_cfg)
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    else:
        save_client_config(cfg)

    username = current_username()
    cfg["username"] = username
    machine = load_machine_config()
    if machine.get("client_id"):
        base_id = str(machine["client_id"])
        cfg["machine_wide"] = True
        cfg["client_id_base"] = base_id
        cfg["client_id"] = session_client_id(base_id, username)
        if machine.get("server_ip"):
            cfg["server_ip"] = machine["server_ip"]
        if machine.get("server_port"):
            cfg["server_port"] = machine["server_port"]
    else:
        cfg["machine_wide"] = False
        cfg["client_id_base"] = cfg.get("client_id") or default_cfg["client_id"]
        cfg["client_id"] = cfg["client_id_base"]
    return cfg


def save_client_config(cfg: dict) -> bool:
    """Simpan keadaan per-user.

    Pada instalasi semua-user, alamat server/token TIDAK disalin ke file
    per-user (tetap hanya di machine_config.json); yang disimpan di sini
    hanya cache aturan, pilihan, dan penanda update user ini.
    """
    try:
        data = dict(cfg or {})
        if data.get("machine_wide"):
            for key in ("server_ip", "server_port", "username", "machine_wide"):
                data.pop(key, None)
            data["client_id"] = data.get("client_id_base") or data.get("client_id")
        else:
            for key in ("username", "machine_wide", "client_id_base"):
                data.pop(key, None)
        cfg_file = get_config_file()
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except Exception:
        return False
