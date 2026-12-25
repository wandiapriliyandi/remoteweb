"""Modul untuk mengelola Auto-Start PC Client saat Windows dinyalakan.

Sejak v1.12.0 client dipasang untuk SEMUA user PC: entri utama di
HKLM\\...\\Run (jalan di tiap user yang login, bukan hanya user tempat
instal). Entri lama HKCU hanya cadangan instalasi per-user lama dan
dibersihkan bila entri HKLM sudah ada, agar tidak jalan dobel.
"""
import os
import sys
import winreg

APP_NAME = "RemotePCWebMonitorClient"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_APPROVED_PATH = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def get_launch_command() -> str:
    """Mendapatkan baris perintah untuk menjalankan client secara background (minimized di tray)."""
    if getattr(sys, "frozen", False):
        exe_path = sys.executable
        return f'"{exe_path}" --minimized'
    python_dir = os.path.dirname(sys.executable)
    pythonw_path = os.path.join(python_dir, "pythonw.exe")
    if not os.path.exists(pythonw_path):
        pythonw_path = sys.executable
    script_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "run_client.py"))
    return f'"{pythonw_path}" "{script_path}" --minimized'


def _read_run_value(hive) -> str:
    try:
        key = winreg.OpenKey(hive, REG_PATH, 0, winreg.KEY_READ)
        try:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return value or ""
        finally:
            winreg.CloseKey(key)
    except Exception:
        return ""


def _write_run_value(hive, command: str) -> bool:
    try:
        key = winreg.OpenKey(hive, REG_PATH, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
        finally:
            winreg.CloseKey(key)
        return True
    except Exception:
        return False


def _delete_run_value(hive) -> bool:
    try:
        key = winreg.OpenKey(hive, REG_PATH, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(key, APP_NAME)
        finally:
            winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return True
    except Exception:
        return False


def is_machine_autostart_enabled() -> bool:
    """True bila auto-start terdaftar untuk semua user (HKLM)."""
    return bool(_read_run_value(winreg.HKEY_LOCAL_MACHINE))


def is_autostart_enabled() -> bool:
    """Mengecek apakah client terdaftar di registry startup Windows (HKLM atau HKCU)."""
    return bool(
        _read_run_value(winreg.HKEY_LOCAL_MACHINE)
        or _read_run_value(winreg.HKEY_CURRENT_USER)
    )


def get_registered_command() -> str:
    """Command auto-start yang berlaku (HKLM didahulukan; kosong bila tidak ada)."""
    return _read_run_value(winreg.HKEY_LOCAL_MACHINE) or _read_run_value(
        winreg.HKEY_CURRENT_USER
    )


def is_disabled_in_task_manager() -> bool:
    """Mengecek apakah entri startup dimatikan lewat Task Manager > Startup apps.

    Windows mencatatnya di StartupApproved\\Run: byte pertama 2 = aktif,
    3 = nonaktif. Dicek di HKLM (semua user) dan HKCU (user ini).
    """
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            key = winreg.OpenKey(hive, REG_APPROVED_PATH, 0, winreg.KEY_READ)
            try:
                value, _ = winreg.QueryValueEx(key, APP_NAME)
            finally:
                winreg.CloseKey(key)
            if value and value[0] == 3:
                return True
        except Exception:
            pass
    return False


def sync_autostart_command() -> bool:
    """Menulis ulang command HKCU bila basi (jalur instalasi per-user lama).

    Entri HKLM tidak disentuh dari sini: mengubahnya butuh admin dan
    installer yang bertanggung jawab; command HKLM yang basi dilaporkan
    ensure_autostart sebagai "machine" agar terlihat di log.
    """
    if is_machine_autostart_enabled():
        return False
    current_cmd = _read_run_value(winreg.HKEY_CURRENT_USER)
    if not current_cmd:
        return False
    expected_cmd = get_launch_command()
    if current_cmd != expected_cmd:
        return _write_run_value(winreg.HKEY_CURRENT_USER, expected_cmd)
    return False


def ensure_autostart(user_enabled: bool = True) -> str:
    """Self-healing auto-start setiap client mulai. Mengembalikan status akhir:

    - "machine": terdaftar untuk semua user (HKLM) oleh installer; entri
      dobel HKCU user ini dibersihkan. Pilihan per-user tidak mematikannya.
    - "off"    : pengguna sendiri mematikan auto-start (config), dihormati.
    - "ok"     : sudah terdaftar dengan command yang benar.
    - "fixed"  : entri hilang atau command-nya basi, sudah didaftarkan ulang.
    - "blocked": terdaftar tapi dimatikan lewat Task Manager.
    - "failed" : pendaftaran ke registry gagal.
    """
    if is_machine_autostart_enabled():
        # Cegah jalan dobel: HKLM sudah meluncurkan client di user ini,
        # entri HKCU sisa instalasi lama tidak diperlukan lagi.
        if _read_run_value(winreg.HKEY_CURRENT_USER):
            _delete_run_value(winreg.HKEY_CURRENT_USER)
        if is_disabled_in_task_manager():
            return "blocked"
        return "machine"
    if not user_enabled:
        return "off"
    if not is_autostart_enabled():
        return "fixed" if enable_autostart() else "failed"
    if sync_autostart_command():
        return "fixed"
    if is_disabled_in_task_manager():
        return "blocked"
    return "ok"


def enable_autostart() -> bool:
    """Daftarkan auto-start. Diutamakan HKLM (semua user, butuh admin);
    bila tidak bisa, cadangan HKCU (user ini saja, cara lama)."""
    cmd = get_launch_command()
    if _write_run_value(winreg.HKEY_LOCAL_MACHINE, cmd):
        _delete_run_value(winreg.HKEY_CURRENT_USER)
        return True
    return _write_run_value(winreg.HKEY_CURRENT_USER, cmd)


def disable_autostart() -> bool:
    """Hapus auto-start. Entri HKLM (semua user) hanya bisa dihapus admin;
    bila gagal, kembalikan False agar GUI tidak mengklaim sudah mati."""
    ok = True
    if is_machine_autostart_enabled():
        ok = _delete_run_value(winreg.HKEY_LOCAL_MACHINE)
    _delete_run_value(winreg.HKEY_CURRENT_USER)
    return ok
