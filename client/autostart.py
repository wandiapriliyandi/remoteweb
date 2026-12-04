"""Modul untuk mengelola Auto-Start PC Client saat Windows dinyalakan."""
import os
import sys
import winreg

APP_NAME = "RemotePCWebMonitorClient"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"

def get_launch_command() -> str:
    """Mendapatkan baris perintah untuk menjalankan client secara background (minimized di tray)."""
    # Jika program dikompilasi jadi exe oleh PyInstaller
    if getattr(sys, 'frozen', False):
        exe_path = sys.executable
        return f'"{exe_path}" --minimized'
    else:
        # Menjalankan script python dengan pythonw.exe (tanpa jendela command prompt hitam)
        python_dir = os.path.dirname(sys.executable)
        pythonw_path = os.path.join(python_dir, "pythonw.exe")
        if not os.path.exists(pythonw_path):
            pythonw_path = sys.executable  # fallback jika pythonw tidak ditemukan

        script_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "run_client.py"))
        return f'"{pythonw_path}" "{script_path}" --minimized'

def is_autostart_enabled() -> bool:
    """Mengecek apakah client sudah terdaftar di registry startup Windows."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        return bool(value)
    except FileNotFoundError:
        return False
    except Exception:
        return False

def get_registered_command() -> str:
    """Membaca command auto-start yang saat ini tersimpan di registry (string kosong jika tidak ada)."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        return value or ""
    except Exception:
        return ""

def is_disabled_in_task_manager() -> bool:
    """Mengecek apakah entri startup ini dimatikan lewat Task Manager > Startup apps.

    Windows mencatatnya di StartupApproved\\Run: byte pertama 2 = aktif, 3 = nonaktif.
    Registry Run tetap terbaca ada walau nonaktif, jadi cek ini perlu terpisah.
    """
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run",
            0, winreg.KEY_READ
        )
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        return bool(value) and value[0] == 3
    except Exception:
        return False

def sync_autostart_command() -> bool:
    """Menulis ulang command auto-start bila isinya tidak persis sama dengan command yang benar.

    Menutup celah lama: sebelumnya hanya argumen --minimized yang diperbaiki,
    sehingga path exe yang basi (file sudah pindah/terhapus) tidak pernah dipulihkan.
    """
    try:
        if not is_autostart_enabled():
            return False
        current_cmd = get_registered_command()
        expected_cmd = get_launch_command()
        if current_cmd != expected_cmd:
            key_write = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key_write, APP_NAME, 0, winreg.REG_SZ, expected_cmd)
            winreg.CloseKey(key_write)
            return True
    except Exception:
        pass
    return False

def ensure_autostart(user_enabled: bool = True) -> str:
    """Self-healing auto-start setiap client mulai. Mengembalikan status akhir:

    - "off"     : pengguna sendiri mematikan auto-start (config), dihormati, tidak diubah.
    - "ok"      : sudah terdaftar dengan command yang benar.
    - "fixed"   : entri hilang atau command-nya basi, sudah didaftarkan/diperbaiki ulang.
    - "blocked" : terdaftar tapi dimatikan lewat Task Manager; hanya bisa diaktifkan lagi dari sana.
    - "failed"  : pendaftaran ke registry gagal.
    """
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
    """Mendaftarkan client ke registry startup Windows agar otomatis berjalan saat PC dinyalakan."""
    try:
        cmd = get_launch_command()
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        winreg.CloseKey(key)
        return True
    except Exception as e:
        print(f"Gagal mengaktifkan auto-start: {e}")
        return False

def disable_autostart() -> bool:
    """Menghapus pendaftaran auto-start dari registry Windows."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, APP_NAME)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return True
    except Exception as e:
        print(f"Gagal menonaktifkan auto-start: {e}")
        return False
