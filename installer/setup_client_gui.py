"""Setup Installer Wizard PC Client: pasang untuk SEMUA user PC (level mesin).

Sejak v1.12.0 installer meminta hak admin sekali, memasang ClientAgent ke
Program Files, konfigurasi bersama ke ProgramData, auto-start HKLM Run
(jalan di user mana pun yang login), dan tugas terjadwal SYSTEM untuk
update. Bukan lagi hanya user tempat instal.
"""
import os
import sys
import shutil
import json
import uuid
import winreg
import subprocess
import time
import customtkinter as ctk
from PIL import Image
from tkinter import messagebox

try:
    from uninstall_gui import perform_uninstall
except (ImportError, ModuleNotFoundError):
    try:
        from installer.uninstall_gui import perform_uninstall
    except (ImportError, ModuleNotFoundError):
        import sys
        _cur_dir = os.path.dirname(os.path.abspath(__file__))
        _par_dir = os.path.dirname(_cur_dir)
        for _p in (_cur_dir, _par_dir):
            if _p not in sys.path:
                sys.path.insert(0, _p)
        try:
            from uninstall_gui import perform_uninstall
        except (ImportError, ModuleNotFoundError):
            from installer.uninstall_gui import perform_uninstall

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

def get_installer_asset_path(filename: str) -> str:
    """Mendapatkan path aset icon untuk installer."""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        p = os.path.join(sys._MEIPASS, "assets", filename)
        if os.path.exists(p):
            return p
    cur_dir = os.path.dirname(os.path.abspath(__file__))
    par_dir = os.path.dirname(cur_dir)
    for base in (cur_dir, par_dir):
        p = os.path.join(base, "assets", filename)
        if os.path.exists(p):
            return p
    return ""


def get_base_dir():
    """Mendapatkan direktori tempat resource/exe berada."""
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def kill_process_by_name(exe_names):
    """Menutup proses lama secara paksa agar file tidak terkunci saat ditimpa."""
    if isinstance(exe_names, str):
        exe_names = [exe_names]
    for name in exe_names:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", name, "/T"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000
            )
        except Exception:
            pass

def safe_copy_file(src: str, dest: str, related_processes=None, retries: int = 5, delay: float = 0.8) -> bool:
    """
    Menyalin file dengan aman ke target.
    Jika target terkunci oleh proses yang berjalan, tutup proses tersebut,
    coba teknik rename fallback, dan lakukan retry loop.
    """
    if not os.path.exists(src):
        return False

    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)

    if related_processes:
        kill_process_by_name(related_processes)
        time.sleep(0.5)

    for attempt in range(retries):
        try:
            shutil.copy2(src, dest)
            return True
        except PermissionError:
            if related_processes:
                kill_process_by_name(related_processes)
            time.sleep(delay)
            try:
                old_temp = dest + f".old_{int(time.time())}"
                if os.path.exists(dest):
                    os.rename(dest, old_temp)
                    shutil.copy2(src, dest)
                    try:
                        os.remove(old_temp)
                    except Exception:
                        pass
                    return True
            except Exception:
                pass
        except Exception:
            time.sleep(delay)

    shutil.copy2(src, dest)
    return True

def create_windows_shortcut(target_exe: str, shortcut_path: str, description: str = ""):
    """Membuat file shortcut .lnk di Windows menggunakan WScript.Shell."""
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(shortcut_path)
        shortcut.TargetPath = target_exe
        shortcut.WorkingDirectory = os.path.dirname(target_exe)
        shortcut.Description = description
        shortcut.Save()
        return True
    except Exception:
        ps_cmd = f'$WshShell = New-Object -ComObject WScript.Shell; $Shortcut = $WshShell.CreateShortcut("{shortcut_path}"); $Shortcut.TargetPath = "{target_exe}"; $Shortcut.WorkingDirectory = "{os.path.dirname(target_exe)}"; $Shortcut.Description = "{description}"; $Shortcut.Save()'
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True, creationflags=0x08000000)
            return True
        except Exception:
            return False

def register_startup(exe_path: str, app_name: str = "RemotePCWebMonitorClient"):
    """Daftarkan auto-start untuk SEMUA user (HKLM Run) dan hapus entri lama
    HKCU user installer agar client tidak jalan dobel di sesi itu."""
    try:
        reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, f'"{exe_path}" --minimized')
        winreg.CloseKey(key)
        try:
            key_user = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key_user, app_name)
            winreg.CloseKey(key_user)
        except Exception:
            pass
        return True
    except Exception as e:
        print(f"Gagal mendaftarkan startup semua user: {e}")
        return False

def register_uninstall_entry(install_dir: str, app_title: str = "Remote PC Web Monitor Client"):
    """Mendaftarkan aplikasi ke Windows Settings > Installed Apps (Control Panel)."""
    try:
        reg_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\RemotePCWebMonitor"
        key = winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, reg_path)
        uninstall_exe = os.path.join(install_dir, "Uninstall.exe")
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, app_title)
        try:
            from shared.protocol import APP_VERSION
        except Exception:
            APP_VERSION = "1.1.0"
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "RemotePCWebMonitor")
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_exe}"')
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(key)
    except Exception as e:
        print(f"Gagal mendaftarkan uninstaller ke Windows: {e}")


def get_machine_install_dir() -> str:
    program_files = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", r"C:\Program Files")
    return os.path.join(program_files, "RemotePCWebMonitor")


def get_machine_data_dir() -> str:
    program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    return os.path.join(program_data, "RemotePCWebMonitor")


def get_legacy_user_dir() -> str:
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    return os.path.join(local_app_data, "RemotePCWebMonitor")


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Minta UAC dan jalankan ulang installer sebagai admin. True bila berhasil diluncurkan."""
    try:
        import ctypes
        if getattr(sys, "frozen", False):
            exe, params = sys.executable, ""
        else:
            exe = sys.executable
            params = f'"{os.path.abspath(__file__)}"'
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return rc > 32
    except Exception:
        return False


def create_update_task(updater_path: str) -> bool:
    """Tugas terjadwal SYSTEM 'RemotePCWebMonitorUpdate' untuk memasang update
    ke Program Files atas permintaan client user biasa. Authenticated Users
    diberi hak menjalankan tugas ini (bukan mengubahnya)."""
    ps_path = updater_path.replace("'", "''")
    script = (
        "$ErrorActionPreference='Stop';"
        f"$action=New-ScheduledTaskAction -Execute '{ps_path}' -Argument '--apply-request';"
        "$principal=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest;"
        "$settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable;"
        "Register-ScheduledTask -TaskName 'RemotePCWebMonitorUpdate' -Action $action "
        "-Principal $principal -Settings $settings -Force | Out-Null;"
        "$svc=New-Object -ComObject Schedule.Service; $svc.Connect();"
        "$task=$svc.GetFolder('\\').GetTask('RemotePCWebMonitorUpdate');"
        "$task.SetSecurityDescriptor('D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGX;;;AU)',0)"
    )
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, creationflags=0x08000000, timeout=60,
        )
        if r.returncode == 0:
            return True
    except Exception:
        pass
    try:
        r = subprocess.run(
            ["schtasks", "/create", "/tn", "RemotePCWebMonitorUpdate",
             "/tr", f'"{updater_path}" --apply-request',
             "/sc", "ONCE", "/st", "23:59", "/ru", "SYSTEM", "/rl", "HIGHEST", "/f"],
            capture_output=True, creationflags=0x08000000, timeout=60,
        )
        return r.returncode == 0
    except Exception:
        return False


def secure_machine_data(machine_config_path: str, update_dir: str):
    """ACL data mesin: config hanya dibaca user biasa (token tidak bisa diubah),
    folder update boleh ditulis user biasa untuk menitipkan permintaan update."""
    try:
        os.makedirs(update_dir, exist_ok=True)
        subprocess.run(
            ["icacls", update_dir, "/grant", "*S-1-5-32-545:(OI)(CI)M"],
            capture_output=True, creationflags=0x08000000, timeout=30,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ["icacls", machine_config_path, "/inheritance:r",
             "/grant", "*S-1-5-18:F", "/grant", "*S-1-5-32-544:F",
             "/grant", "*S-1-5-32-545:R"],
            capture_output=True, creationflags=0x08000000, timeout=30,
        )
    except Exception:
        pass


class ClientInstallerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Setup Wizard - PC Client Agent")
        self.geometry("540x510")
        self.resizable(False, False)

        ico_file = get_installer_asset_path('icon.ico')
        if ico_file and os.path.exists(ico_file):
            try:
                self.iconbitmap(default=ico_file)
            except Exception:
                self.iconbitmap(ico_file)
            except Exception:
                pass

        self.auto_start_var = ctk.BooleanVar(value=True)
        self.create_desktop_var = ctk.BooleanVar(value=False)

        self.install_dir = get_machine_install_dir()
        self.legacy_dir = get_legacy_user_dir()
        self.is_already_installed = (
            os.path.exists(os.path.join(self.install_dir, "ClientAgent.exe"))
            or os.path.exists(os.path.join(self.legacy_dir, "ClientAgent.exe"))
        )

        self._build_ui()

    def _build_ui(self):
        # 1. Header Banner
        header = ctk.CTkFrame(self, height=80, corner_radius=0, fg_color="#0f172a")
        header.pack(fill="x")
        header.pack_propagate(False)

        banner_box = ctk.CTkFrame(header, fg_color="transparent")
        banner_box.pack(anchor="w", padx=24, pady=(12, 2))

        logo_file = get_installer_asset_path("logo.png")
        if logo_file and os.path.exists(logo_file):
            try:
                pil_logo = Image.open(logo_file).convert("RGBA")
                self.header_logo = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(46, 46))
                lbl_icon = ctk.CTkLabel(banner_box, image=self.header_logo, text="")
                lbl_icon.pack(side="left", padx=(0, 12))
            except Exception:
                pass

        text_col = ctk.CTkFrame(banner_box, fg_color="transparent")
        text_col.pack(side="left")

        title = ctk.CTkLabel(
            text_col,
            text="Pasang Client Agent (PC Target)",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#38bdf8"
        )
        title.pack(anchor="w")

        sub_title = ctk.CTkLabel(
            header,
            text="Aplikasi pemantau & filter browser otomatis di latar belakang",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        sub_title.pack(anchor="w", padx=24)

        # 2. Main Body
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=14)

        # Card Pengaturan Server
        card_server = ctk.CTkFrame(body, corner_radius=8, fg_color="#1e293b")
        card_server.pack(fill="x", pady=(0, 10))

        lbl_server_title = ctk.CTkLabel(
            card_server,
            text="📡 Alamat Server Admin:",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#38bdf8"
        )
        lbl_server_title.pack(anchor="w", padx=16, pady=(10, 4))

        row_srv = ctk.CTkFrame(card_server, fg_color="transparent")
        row_srv.pack(fill="x", padx=16, pady=(0, 10))

        lbl_ip = ctk.CTkLabel(row_srv, text="IP Server:", font=ctk.CTkFont(size=12))
        lbl_ip.pack(side="left", padx=(0, 6))

        self.entry_ip = ctk.CTkEntry(row_srv, width=170, font=ctk.CTkFont(size=12), placeholder_text="192.168.1.100")
        
        # Load IP yang sudah ada jika pernah dipasang
        default_ip = "127.0.0.1"
        default_port = 8765
        cfg_path = os.path.join(get_machine_data_dir(), "machine_config.json")
        if not os.path.exists(cfg_path):
            cfg_path = os.path.join(self.legacy_dir, "client_config.json")
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    c = json.load(f)
                    default_ip = c.get("server_ip", default_ip)
                    default_port = c.get("server_port", default_port)
            except Exception:
                pass

        self.entry_ip.insert(0, default_ip)
        self.entry_ip.pack(side="left", padx=(0, 12))

        lbl_port = ctk.CTkLabel(row_srv, text="Port:", font=ctk.CTkFont(size=12))
        lbl_port.pack(side="left", padx=(0, 6))

        self.entry_port = ctk.CTkEntry(row_srv, width=70, font=ctk.CTkFont(size=12))
        self.entry_port.insert(0, str(default_port))
        self.entry_port.pack(side="left")

        # Card Opsi Instalasi
        card_opt = ctk.CTkFrame(body, corner_radius=8, fg_color="#1e293b")
        card_opt.pack(fill="x", pady=(0, 10))

        lbl_opt_title = ctk.CTkLabel(
            card_opt,
            text="⚙️ Opsi Pemasangan:",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#38bdf8"
        )
        lbl_opt_title.pack(anchor="w", padx=16, pady=(10, 4))

        self.chk_autostart = ctk.CTkCheckBox(
            card_opt,
            text="Jalankan otomatis di SEMUA user PC ini saat login (HKLM Run)",
            variable=self.auto_start_var,
            font=ctk.CTkFont(size=12)
        )
        self.chk_autostart.pack(anchor="w", padx=16, pady=(2, 2))

        lbl_hint_autostart = ctk.CTkLabel(
            card_opt,
            text="   ↳ User mana pun yang login, client langsung aktif di System Tray.",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        lbl_hint_autostart.pack(anchor="w", padx=16, pady=(0, 6))

        self.chk_desktop = ctk.CTkCheckBox(
            card_opt,
            text="Buat shortcut di Layar Desktop",
            variable=self.create_desktop_var,
            font=ctk.CTkFont(size=12)
        )
        self.chk_desktop.pack(anchor="w", padx=16, pady=(2, 10))

        # Info Box
        card_info = ctk.CTkFrame(body, corner_radius=8, fg_color="#111827")
        card_info.pack(fill="x")

        status_text = "💡 Informasi:\n• Client dipasang untuk SEMUA user PC ini (Program Files, perlu hak Admin/UAC sekali).\n• Konfigurasi bersama di ProgramData; tiap user yang login client jalan otomatis.\n• Bekerja senyap di latar belakang dan menutup tab web terlarang."
        if self.is_already_installed:
            status_text += "\n• Status: Aplikasi saat ini SUDAH TERPASANG di komputer ini."

        lbl_info = ctk.CTkLabel(
            card_info,
            text=status_text,
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8" if not self.is_already_installed else "#38bdf8",
            justify="left"
        )
        lbl_info.pack(anchor="w", padx=14, pady=10)

        # 3. Footer Bar
        footer = ctk.CTkFrame(self, height=60, corner_radius=0, fg_color="#0f172a")
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        if self.is_already_installed:
            btn_uninstall = ctk.CTkButton(
                footer,
                text="🗑️ Copot (Uninstall)",
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color="#dc2626",
                hover_color="#b91c1c",
                height=36,
                command=self._do_uninstall_flow
            )
            btn_uninstall.pack(side="left", padx=24, pady=12)

        install_btn_text = "Pasang Ulang / Perbarui  ▶" if self.is_already_installed else "Pasang Sekarang (Install Client)  ▶"
        self.btn_install = ctk.CTkButton(
            footer,
            text=install_btn_text,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#0284c7",
            hover_color="#0369a1",
            height=36,
            command=self._do_install
        )
        self.btn_install.pack(side="right", padx=24, pady=12)

    def _do_uninstall_flow(self):
        if messagebox.askyesno(
            "Konfirmasi Pencopotan",
            "Apakah Anda yakin ingin mencopot pemasangan Client Agent dari komputer ini?\n\nAplikasi dan seluruh pengaturannya akan dihapus."
        ):
            success, msg = perform_uninstall(remove_config=True)
            if success:
                messagebox.showinfo("Pencopotan Berhasil", "Client Agent telah berhasil dicopot dari komputer ini.")
                self.destroy()
            else:
                messagebox.showwarning("Peringatan", f"Sebagian komponen mungkin belum terhapus:\n{msg}")

    def _do_install(self):
        server_ip = self.entry_ip.get().strip()
        server_port_str = self.entry_port.get().strip()

        if not server_ip:
            messagebox.showwarning("Peringatan", "Alamat IP server tidak boleh kosong.")
            return

        try:
            server_port = int(server_port_str)
        except ValueError:
            messagebox.showwarning("Peringatan", "Port server harus berupa angka.")
            return

        app_name = "ClientAgent.exe"
        shortcut_title = "Client Agent - Web Monitor"

        install_dir = self.install_dir
        os.makedirs(install_dir, exist_ok=True)

        target_exe = os.path.join(install_dir, app_name)

        # Cari file master ClientAgent.exe
        base_dir = get_base_dir()
        possible_src = [
            os.path.join(base_dir, app_name),
            os.path.join(base_dir, "dist", app_name),
            os.path.join(os.path.dirname(base_dir), "dist", app_name)
        ]
        src_exe = None
        for p in possible_src:
            if os.path.exists(p):
                src_exe = p
                break

        if not src_exe:
            messagebox.showerror("Eror", f"File '{app_name}' tidak ditemukan.\nPastikan file master instalasi lengkap.")
            return

        try:
            # 1. Tutup proses lama & salin file exe ke folder instalasi
            safe_copy_file(src_exe, target_exe, related_processes=["ClientAgent.exe"])

            # 2. Salin Updater.exe jika tersedia
            possible_updater = [
                os.path.join(base_dir, "assets", "Updater.exe"),
                os.path.join(base_dir, "Updater.exe"),
                os.path.join(os.path.dirname(base_dir), "assets", "Updater.exe"),
                os.path.join(os.path.dirname(base_dir), "dist", "assets", "Updater.exe")
            ]
            updater_target = os.path.join(install_dir, "Updater.exe")
            for up in possible_updater:
                if os.path.exists(up):
                    try:
                        safe_copy_file(up, updater_target, related_processes=["Updater.exe"])
                    except Exception:
                        pass
                    break

            # 3. Salin Uninstall.exe jika ada
            possible_uninst = [
                os.path.join(base_dir, "Uninstall.exe"),
                os.path.join(base_dir, "dist", "Uninstall.exe"),
                os.path.join(os.path.dirname(base_dir), "dist", "Uninstall.exe")
            ]
            uninst_target = os.path.join(install_dir, "Uninstall.exe")
            for up in possible_uninst:
                if os.path.exists(up):
                    try:
                        safe_copy_file(up, uninst_target, related_processes=["Uninstall.exe"])
                    except Exception:
                        pass
                    break

            # 3. Konfigurasi MESIN bersama semua user di ProgramData.
            # client_id lama dipertahankan (dari config mesin / instalasi
            # per-user lama) agar identitas PC di hub tidak berubah.
            machine_dir = get_machine_data_dir()
            os.makedirs(machine_dir, exist_ok=True)
            machine_config_path = os.path.join(machine_dir, "machine_config.json")
            legacy_config_path = os.path.join(self.legacy_dir, "client_config.json")
            client_id = str(uuid.uuid4())[:12]
            cached_rules = ["youtube", "facebook", "instagram", "tiktok",
                            "twitter", "roblox", "judi", "slot"]
            for old_path in (machine_config_path, legacy_config_path):
                if os.path.exists(old_path):
                    try:
                        with open(old_path, "r", encoding="utf-8") as f:
                            old_cfg = json.load(f)
                        if old_cfg.get("client_id"):
                            client_id = str(old_cfg["client_id"]).split("__")[0]
                        if old_cfg.get("cached_rules"):
                            cached_rules = old_cfg["cached_rules"]
                        break
                    except Exception:
                        pass
            with open(machine_config_path, "w", encoding="utf-8") as f:
                json.dump({
                    "client_id": client_id,
                    "server_ip": server_ip,
                    "server_port": server_port,
                }, f, indent=4, ensure_ascii=False)
            update_dir = os.path.join(machine_dir, "update")
            secure_machine_data(machine_config_path, update_dir)

            # Keadaan per-user installer: cache aturan saja, alamat/token
            # tidak lagi disalin ke AppData user.
            try:
                os.makedirs(self.legacy_dir, exist_ok=True)
                with open(legacy_config_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "client_id": client_id,
                        "auto_minimize": True,
                        "autostart_enabled": True,
                        "cached_rules": cached_rules,
                    }, f, indent=4, ensure_ascii=False)
            except Exception:
                pass

            # 4. Shortcut Start Menu untuk semua user (ProgramData)
            program_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
            start_menu_programs = os.path.join(
                program_data, r"Microsoft\Windows\Start Menu\Programs", "RemotePCWebMonitor")
            os.makedirs(start_menu_programs, exist_ok=True)
            start_shortcut = os.path.join(start_menu_programs, f"{shortcut_title}.lnk")
            create_windows_shortcut(target_exe, start_shortcut, description=shortcut_title)

            if os.path.exists(uninst_target):
                uninst_sc = os.path.join(start_menu_programs, "Copot Pemasangan (Uninstall).lnk")
                create_windows_shortcut(uninst_target, uninst_sc, description="Copot Pemasangan Client")
                register_uninstall_entry(install_dir, "Remote PC Web Monitor Client")

            # 5. Shortcut desktop publik (semua user) jika dipilih
            if self.create_desktop_var.get():
                public_dir = os.environ.get("PUBLIC", r"C:\Users\Public")
                shortcut_path = os.path.join(public_dir, "Desktop", f"{shortcut_title}.lnk")
                create_windows_shortcut(target_exe, shortcut_path, description=shortcut_title)

            # 6. Auto-start semua user (HKLM) + tugas update SYSTEM
            if self.auto_start_var.get():
                register_startup(target_exe)
            task_ok = create_update_task(updater_target) if os.path.exists(updater_target) else False

            # 7. Migrasi: hapus exe lama per-user agar tidak ada dua salinan
            # yang berebut jalan (config per-user tetap, isinya keadaan user).
            legacy_exe = os.path.join(self.legacy_dir, "ClientAgent.exe")
            if os.path.exists(legacy_exe) and os.path.abspath(legacy_exe) != os.path.abspath(target_exe):
                try:
                    os.remove(legacy_exe)
                except Exception:
                    try:
                        os.rename(legacy_exe, legacy_exe + f".old_{int(time.time())}")
                    except Exception:
                        pass

            # 8. Tampilkan pesan berhasil
            shown_server = server_ip.split("?")[0]
            success_msg = (f"Instalasi Client Agent untuk SEMUA user Berhasil!\n\n"
                           f"Target Server: {shown_server}:{server_port}\nLokasi: {target_exe}")
            if self.auto_start_var.get():
                success_msg += "\nAuto-Start: AKTIF di semua user (HKLM, langsung ke System Tray saat login)"
            success_msg += ("\nUpdate otomatis: tugas SYSTEM terdaftar." if task_ok
                            else "\nPERINGATAN: tugas update SYSTEM gagal dibuat; update berikutnya perlu Setup Client lagi.")

            if messagebox.askyesno("Instalasi Selesai", f"{success_msg}\n\nApakah Anda ingin langsung menjalankan aplikasi sekarang di latar belakang (System Tray)?"):
                subprocess.Popen([target_exe, "--minimized"], cwd=install_dir)

            self.destroy()

        except Exception as e:
            messagebox.showerror("Gagal Memasang", f"Terjadi kesalahan saat instalasi:\n{e}")

def run_client_installer():
    if not is_admin():
        # Pasang untuk semua user butuh admin sekali (Program Files + HKLM).
        if relaunch_as_admin():
            return
        root = ctk.CTk()
        root.withdraw()
        messagebox.showerror(
            "Butuh Hak Admin",
            "Memasang client untuk semua user PC ini butuh hak Admin.\n"
            "Jalankan Setup Client lagi dan setujui permintaan UAC.")
        root.destroy()
        return
    app = ClientInstallerApp()
    app.mainloop()

if __name__ == "__main__":
    run_client_installer()
