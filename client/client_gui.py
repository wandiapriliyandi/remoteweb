"""Antarmuka GUI Client Desktop (PC Target) dengan Integrasi System Tray."""
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
from PIL import Image, ImageDraw
import pystray

import shutil
from shared.protocol import APP_VERSION
from client.client_core import ClientEngine
from client.autostart import (
    is_autostart_enabled,
    is_machine_autostart_enabled,
    enable_autostart,
    disable_autostart,
    ensure_autostart
)
from client.config import save_client_config

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

def get_asset_path(filename: str) -> str:
    """Mendapatkan path absolut ke file aset, kompatibel dengan PyInstaller."""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        p = os.path.join(sys._MEIPASS, "assets", filename)
        if os.path.exists(p):
            return p
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base_dir, "assets", filename)
    if os.path.exists(p):
        return p
    return ""

def cleanup_old_runtimes():
    """Membersihkan folder cache _MEI lama di AppData runtime agar hemat ruang disk."""
    try:
        local_app = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
        rt_dir = os.path.join(local_app, "RemotePCWebMonitor", "runtime")
        if not os.path.exists(rt_dir):
            return
        current_mei = os.path.abspath(getattr(sys, "_MEIPASS", ""))
        for item in os.listdir(rt_dir):
            full_path = os.path.abspath(os.path.join(rt_dir, item))
            if item.startswith("_MEI") and os.path.isdir(full_path) and full_path != current_mei:
                try:
                    shutil.rmtree(full_path, ignore_errors=True)
                except Exception:
                    pass
    except Exception:
        pass

def create_tray_icon_image():
    """Membuat atau memuat ikon perisai untuk System Tray."""
    ico_path = get_asset_path("icon.ico")
    png_path = get_asset_path("logo.png")
    for p in (png_path, ico_path):
        if p and os.path.exists(p):
            try:
                return Image.open(p).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
            except Exception:
                pass

    img = Image.new("RGBA", (64, 64), color=(0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([2, 2, 62, 62], fill="#0284c7", outline="#38bdf8", width=3)
    draw.polygon([(32, 14), (48, 22), (48, 40), (32, 50), (16, 40), (16, 22)], fill="#ffffff")
    return img

def show_banner_window(text: str):
    """Jendela banner mandiri (proses sendiri) supaya tetap tampil walau
    aplikasi utama sedang sembunyi di System Tray."""
    win = tk.Tk()
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    try:
        win.attributes("-alpha", 0.97)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    width = min(sw - 40, 900)
    x = (sw - width) // 2
    warning = text.startswith("PERINGATAN")
    if warning:
        text = text.split("\n", 1)[1] if "\n" in text else text
    bg = "#7f1d1d" if warning else "#0b3b5c"
    border = "#ef4444" if warning else "#38bdf8"
    label = "⚠ PERINGATAN — SITUS DIBLOKIR" if warning else "PESAN DARI ADMIN"
    label_fg = "#fecaca" if warning else "#7dd3fc"
    win.geometry(f"{width}x130+{x}+18")
    win.configure(bg=bg, highlightbackground=border, highlightthickness=3 if warning else 2)
    tk.Label(win, text=label, bg=bg, fg=label_fg,
             font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(12, 0))
    tk.Label(win, text=text, bg=bg, fg="#ffffff", font=("Segoe UI", 17, "bold"),
             wraplength=width - 110, justify="left").pack(anchor="w", padx=18, pady=(2, 12))
    tk.Button(win, text="Tutup", command=win.destroy,
              bg="#b91c1c" if warning else "#0369a1", fg="#ffffff",
              activebackground="#dc2626" if warning else "#0284c7", activeforeground="#ffffff", relief="flat",
              font=("Segoe UI", 11, "bold"), padx=16, pady=6, cursor="hand2").place(
                  relx=1.0, rely=0.5, anchor="e", x=-14)
    win.lift()
    win.focus_force()
    win.after(60000, win.destroy)
    win.mainloop()


class ClientApp(ctk.CTk):
    def __init__(self, start_minimized: bool = False):
        super().__init__()

        self.title("Client Agent - Remote Web Monitor & Filter")
        # Jendela diperlebar: pada lebar lama (640) tulisan header kanan
        # ("Terhubung ke Server" + label IP & versi) terpotong di sisi kanan.
        self.geometry("780x560")
        self.minsize(740, 500)

        ico_file = get_asset_path('icon.ico')
        if ico_file and os.path.exists(ico_file):
            try:
                self.iconbitmap(default=ico_file)
            except Exception:
                self.iconbitmap(ico_file)
            except Exception:
                pass

        self._is_in_tray = start_minimized

        # Jika diminta start_minimized (misal saat boot komputer), sembunyikan jendela sebelum digambar
        if start_minimized:
            self.withdraw()

        self.engine = ClientEngine()
        self.engine.on_log = self._append_log_threadsafe
        self.engine.on_connection_status = self._on_connection_change_threadsafe
        self.engine.on_activity_detected = self._on_activity_detected_threadsafe
        self.engine.on_banner = self._show_banner_threadsafe
        self._banner_win = None

        # System tray setup
        self.tray_icon = None

        self._build_ui()

        # 1. Tombol X (Close) NORMAL: menutup aplikasi sepenuhnya seperti umumnya
        # Tombol X hanya meminimalkan ke tray, client tetap jalan.
        # Keluar sungguhan hanya lewat menu Keluar di tray.
        self.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

        # 2. Tombol Minimize (_): otomatis menyembunyikan jendela ke System Tray
        self.bind("<Unmap>", self._on_minimize_to_tray)

        # Inisialisasi System Tray Icon di latar belakang
        self._setup_tray()

        # Self-healing auto-start: daftarkan ulang bila entri registry hilang/basi,
        # kecuali pengguna sendiri yang mematikannya lewat switch (tersimpan di config).
        autostart_status = ensure_autostart(self.engine.config.get("autostart_enabled", True))
        if autostart_status == "machine":
            self._append_log("Auto-start aktif untuk SEMUA user PC ini (terdaftar level mesin); client jalan otomatis di user mana pun yang login.")
        elif autostart_status == "fixed":
            self._append_log("Auto-start Windows dipulihkan otomatis (entri startup sebelumnya hilang/basi).")
        elif autostart_status == "blocked":
            self._append_log("PERINGATAN: Auto-start terdaftar tapi dimatikan di Task Manager > Startup apps. Aktifkan lagi dari sana agar client jalan saat PC nyala.")
        self._refresh_autostart_switch()

        # Jalankan engine client setelah mainloop aktif dan stabil
        self.after(150, self.engine.start)

        if start_minimized:
            # Pastikan tetap withdraw setelah build UI selesai
            self.withdraw()
            self._append_log("Aplikasi berjalan di latar belakang (System Tray).")

    def _build_ui(self):
        # 1. Header
        header = ctk.CTkFrame(self, corner_radius=10, fg_color="#1e293b")
        header.pack(fill="x", padx=16, pady=(16, 10))

        # Logo Visual & Judul
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", padx=16, pady=8)

        logo_file = get_asset_path("logo.png")
        if logo_file and os.path.exists(logo_file):
            try:
                pil_logo = Image.open(logo_file).convert("RGBA")
                self.header_logo = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(36, 36))
                lbl_icon = ctk.CTkLabel(title_box, image=self.header_logo, text="")
                lbl_icon.pack(side="left", padx=(0, 10))
            except Exception:
                pass

        title_lbl = ctk.CTkLabel(
            title_box,
            text="WEB MONITOR CLIENT AGENT",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#38bdf8"
        )
        title_lbl.pack(side="left")

        # Badge Versi Aktif
        lbl_ver = ctk.CTkLabel(
            title_box,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#38bdf8",
            fg_color="#0f172a",
            corner_radius=6,
            padx=6,
            pady=2
        )
        lbl_ver.pack(side="left", padx=8)

        # Kolom kanan header: status koneksi + alamat IP PC client ini sendiri
        right_box = ctk.CTkFrame(header, fg_color="transparent")
        right_box.pack(side="right", padx=16, pady=8)

        self.lbl_status = ctk.CTkLabel(
            right_box,
            text="● Menghubungkan...",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#f59e0b"
        )
        self.lbl_status.pack(anchor="e")

        # Sama seperti header server: titik hijau + IP PC ini + versi aplikasi
        self.lbl_my_ip = ctk.CTkLabel(
            right_box,
            text=f"🟢 {self.engine.get_local_ip()} (v{APP_VERSION})",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#4ade80"
        )
        self.lbl_my_ip.pack(anchor="e")

        # IP bisa berubah (pindah WiFi / DHCP), segarkan tampilannya berkala
        self.after(30000, self._refresh_my_ip)

        # 2. Pengaturan Server & Auto-Start Card
        cfg_frame = ctk.CTkFrame(self, corner_radius=10)
        cfg_frame.pack(fill="x", padx=16, pady=6)

        # Baris IP & Port
        row1 = ctk.CTkFrame(cfg_frame, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(10, 6))

        lbl_ip = ctk.CTkLabel(row1, text="Alamat Server:", font=ctk.CTkFont(size=13))
        lbl_ip.pack(side="left", padx=(0, 6))

        self.entry_ip = ctk.CTkEntry(row1, width=340, font=ctk.CTkFont(size=13))
        self.entry_ip.insert(0, self.engine.server_ip)
        self.entry_ip.pack(side="left", padx=(0, 10))

        lbl_port = ctk.CTkLabel(row1, text="Port:", font=ctk.CTkFont(size=13))
        lbl_port.pack(side="left", padx=(0, 6))

        self.entry_port = ctk.CTkEntry(row1, width=70, font=ctk.CTkFont(size=13))
        self.entry_port.insert(0, str(self.engine.server_port))
        self.entry_port.pack(side="left", padx=(0, 10))

        btn_save_ip = ctk.CTkButton(
            row1,
            text="Terapkan",
            width=100,
            command=self._apply_server_ip,
            fg_color="#2563eb",
            hover_color="#1d4ed8"
        )
        btn_save_ip.pack(side="right")

        # Baris Auto-Start Switch
        row2 = ctk.CTkFrame(cfg_frame, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=(4, 10))

        self.switch_autostart = ctk.CTkSwitch(
            row2,
            text="Jalankan otomatis saat PC dinyalakan (Run on Startup Windows)",
            font=ctk.CTkFont(size=13),
            command=self._toggle_autostart
        )
        self.switch_autostart.pack(side="left")

        lbl_hint = ctk.CTkLabel(
            row2,
            text="(Otomatis langsung ke System Tray saat komputer baru nyala)",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8"
        )
        lbl_hint.pack(side="left", padx=8)

        if is_autostart_enabled():
            self.switch_autostart.select()
        else:
            self.switch_autostart.deselect()

        # 3. Card Monitoring Browser Saat Ini
        live_card = ctk.CTkFrame(self, corner_radius=10, fg_color="#111827")
        live_card.pack(fill="x", padx=16, pady=6)

        live_title = ctk.CTkLabel(
            live_card,
            text="⚡ Status Browser PC Saat Ini",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#9ca3af"
        )
        live_title.pack(anchor="w", padx=12, pady=(8, 2))

        self.lbl_current_browser = ctk.CTkLabel(
            live_card,
            text="Browser Aktif: Menunggu aktivitas peramban...",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.lbl_current_browser.pack(anchor="w", padx=12, pady=2)

        self.lbl_current_title = ctk.CTkLabel(
            live_card,
            text="Judul / Link: -",
            font=ctk.CTkFont(size=12),
            text_color="#cbd5e1"
        )
        self.lbl_current_title.pack(anchor="w", padx=12, pady=(0, 8))

        # 4. Kotak Log Aktivitas
        log_frame = ctk.CTkFrame(self, corner_radius=10)
        log_frame.pack(fill="both", expand=True, padx=16, pady=6)

        log_lbl = ctk.CTkLabel(log_frame, text="Log Aktivitas Client:", font=ctk.CTkFont(size=12, weight="bold"))
        log_lbl.pack(anchor="w", padx=12, pady=(6, 2))

        self.txt_log = ctk.CTkTextbox(log_frame, font=ctk.CTkFont(family="Consolas", size=11))
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 6))

        # 5. Tombol Sembunyikan ke Tray
        bottom_frame = ctk.CTkFrame(self, fg_color="transparent")
        bottom_frame.pack(fill="x", padx=16, pady=(4, 16))

        btn_minimize = ctk.CTkButton(
            bottom_frame,
            text="📥 Sembunyikan ke System Tray",
            fg_color="#0369a1",
            hover_color="#0284c7",
            command=self._hide_to_tray
        )
        btn_minimize.pack(side="right")

        # Tombol Cek Update manual (seperti di aplikasi server): periksa & pasang versi terbaru dari GitHub
        self.btn_check_update = ctk.CTkButton(
            bottom_frame,
            text="🔄 Cek Update",
            fg_color="#0f766e",
            hover_color="#115e59",
            command=self._check_update_action
        )
        self.btn_check_update.pack(side="left")

        self.lbl_update_status = ctk.CTkLabel(
            bottom_frame,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8"
        )
        self.lbl_update_status.pack(side="left", padx=10)

    def _check_update_action(self):
        """Tombol Cek Update: periksa versi terbaru di GitHub (seperti di aplikasi server)."""
        self.btn_check_update.configure(state="disabled")
        self.lbl_update_status.configure(text="Memeriksa update...")
        threading.Thread(target=self._check_update_worker, daemon=True).start()

    def _check_update_worker(self):
        from client.updater import check_latest_client_release
        info = check_latest_client_release()

        def _finish_check():
            self.btn_check_update.configure(state="normal")
            if info.get("error"):
                self.lbl_update_status.configure(text="Pemeriksaan gagal.")
                self._append_log(f"🔄 Cek update manual gagal: {info['error']}")
                messagebox.showwarning("Cek Update", f"Tidak bisa memeriksa update.\n{info['error']}")
                return
            latest = info.get("latest_version", APP_VERSION)
            if not info.get("has_update"):
                self.lbl_update_status.configure(text=f"Sudah versi terbaru (v{APP_VERSION}).")
                messagebox.showinfo("Cek Update", f"Aplikasi client sudah pada versi terbaru (v{APP_VERSION}).")
                return
            self.lbl_update_status.configure(text=f"Versi baru tersedia: v{latest}")
            if messagebox.askyesno(
                "Update Tersedia",
                f"Versi terbaru v{latest} tersedia (saat ini v{APP_VERSION}).\n\n"
                "Unduh & pasang sekarang? Aplikasi akan restart otomatis sesudah update."
            ):
                self.btn_check_update.configure(state="disabled")
                self._append_log(f"🔄 Memasang update manual ke v{latest} dari GitHub...")
                threading.Thread(target=self._manual_update_worker, args=(info,), daemon=True).start()

        self.after(0, _finish_check)

    def _manual_update_worker(self, info):
        from client.updater import perform_auto_update

        def _on_status(status, percent, detail=""):
            def _ui():
                if status == "downloading":
                    self.lbl_update_status.configure(text=f"Mengunduh update: {percent}%")
                elif status == "installing":
                    self.lbl_update_status.configure(text="Memasang & restart...")
                elif status == "failed":
                    self.lbl_update_status.configure(text="Update gagal.")
                    self.btn_check_update.configure(state="normal")
                    messagebox.showerror(
                        "Update Gagal",
                        f"Update ke v{info.get('latest_version')} gagal.\n"
                        f"{detail or 'Periksa koneksi internet lalu coba lagi.'}"
                    )
            self.after(0, _ui)

        perform_auto_update(
            info.get("download_url", ""),
            _on_status,
            version=info.get("latest_version", ""),
            expected_sha256=info.get("sha256", "")
        )

    def _setup_tray(self):
        """Menyiapkan ikon System Tray di Windows taskbar (pojok kanan bawah dekat jam)."""
        image = create_tray_icon_image()
        menu = pystray.Menu(
            pystray.MenuItem("Buka Aplikasi", self._show_from_tray, default=True),
            pystray.MenuItem("Keluar (Exit)", self._exit_from_tray)
        )
        self.tray_icon = pystray.Icon("RemotePCClient", image, "Remote Web Monitor Client", menu)

        # Jalankan tray di thread terpisah
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _on_minimize_to_tray(self, event=None):
        """Dipicu saat tombol minimize (_) ditekan di pojok kanan atas jendela."""
        if event is not None and event.widget != self:
            return
        if self.state() == "iconic" and not self._is_in_tray:
            self._is_in_tray = True
            # Berikan sedikit jeda sebelum withdraw agar animasi Windows selesai
            self.after(50, self._perform_hide_to_tray)

    def _perform_hide_to_tray(self):
        self.withdraw()
        self._append_log("Aplikasi diminimalkan ke System Tray (Pojok kanan bawah dekat jam).")

    def _hide_to_tray(self):
        """Sembunyikan jendela manual ke System Tray."""
        self._is_in_tray = True
        self.withdraw()
        self._append_log("Aplikasi disembunyikan ke System Tray.")

    def _show_from_tray(self, icon=None, item=None):
        """Memunculkan kembali jendela dari System Tray ke layar."""
        self.after(0, self._restore_window)

    def _restore_window(self):
        self._is_in_tray = False
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()
        self.attributes('-topmost', True)
        self.after(100, lambda: self.attributes('-topmost', False))

    def _exit_from_tray(self, icon=None, item=None):
        """Keluar sepenuhnya dari menu klik kanan System Tray."""
        self.after(0, self._on_exit)

    def _on_exit(self):
        """Tutup normal ketika tombol X ditekan atau menu Keluar dipilih."""
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.engine.stop()
        self.destroy()

    def _apply_server_ip(self):
        ip = self.entry_ip.get().strip()
        port_str = self.entry_port.get().strip()
        if not ip:
            messagebox.showwarning("Peringatan", "Alamat server tidak boleh kosong. Isi IP server LAN, atau URL wss:// hub Cloudflare termasuk tokennya.")
            return
        try:
            port = int(port_str)
        except ValueError:
            messagebox.showwarning("Peringatan", "Port harus berupa angka.")
            return

        self.engine.update_server_target(ip, port)
        messagebox.showinfo("Berhasil", "Target server diterapkan. Status koneksi di atas akan berubah bila berhasil terhubung.")

    def _refresh_autostart_switch(self):
        """Samakan tampilan switch dengan keadaan registry + pilihan pengguna."""
        if is_machine_autostart_enabled():
            # Level mesin: berlaku semua user, hanya admin/installer yang mengubah.
            self.switch_autostart.select()
            self.switch_autostart.configure(
                state="disabled",
                text="Jalankan otomatis di SEMUA user PC ini (diatur installer/admin)",
            )
        elif self.engine.config.get("autostart_enabled", True) and is_autostart_enabled():
            self.switch_autostart.select()
        else:
            self.switch_autostart.deselect()

    def _toggle_autostart(self):
        if self.switch_autostart.get():
            if enable_autostart():
                self.engine.config["autostart_enabled"] = True
                save_client_config(self.engine.config)
                self._append_log("Auto-start Windows AKTIF (Otomatis berjalan di System Tray saat PC boot).")
            else:
                self.switch_autostart.deselect()
                messagebox.showerror("Gagal", "Gagal mengaktifkan auto-start di registry Windows.")
        else:
            if disable_autostart():
                self.engine.config["autostart_enabled"] = False
                save_client_config(self.engine.config)
                self._append_log("Auto-start Windows DINONAKTIFKAN.")
            else:
                self.switch_autostart.select()
                messagebox.showerror("Gagal", "Gagal menonaktifkan auto-start di registry Windows.")

    def _refresh_my_ip(self):
        """Perbarui label alamat IP PC ini, lalu jadwalkan penyegaran berikutnya."""
        try:
            self.lbl_my_ip.configure(text=f"🟢 {self.engine.get_local_ip()} (v{APP_VERSION})")
        except Exception:
            pass
        self.after(30000, self._refresh_my_ip)

    def _on_connection_change_threadsafe(self, is_online: bool):
        self.after(0, lambda: self._update_connection_badge(is_online))

    def _update_connection_badge(self, is_online: bool):
        if is_online:
            self.lbl_status.configure(text="● Terhubung ke Server", text_color="#10b981")
        else:
            self.lbl_status.configure(text="● Menghubungkan...", text_color="#f59e0b")

    def _on_activity_detected_threadsafe(self, browser: str, title: str, is_blocked: bool):
        self.after(0, lambda: self._update_activity_display(browser, title, is_blocked))

    def _update_activity_display(self, browser: str, title: str, is_blocked: bool):
        b_text = f"Browser Aktif: {browser}"
        if is_blocked:
            b_text += " [AKSI: TAB DITUTUP OTOMATIS]"
            self.lbl_current_browser.configure(text=b_text, text_color="#ef4444")
        else:
            self.lbl_current_browser.configure(text=b_text, text_color="#38bdf8")

        self.lbl_current_title.configure(text=f"Judul / Link: {title[:80]}")

    def _show_banner_threadsafe(self, text: str):
        self.after(0, lambda: self._show_banner(text))

    def _show_banner(self, text: str):
        # Banner dijalankan sebagai proses mandiri: jendela anak dari aplikasi
        # yang sedang withdraw di tray tidak tampil di layar.
        try:
            import subprocess
            if getattr(sys, "frozen", False):
                subprocess.Popen([sys.executable, "--banner", text])
                return
        except Exception:
            pass
        threading.Thread(target=show_banner_window, args=(text,), daemon=True).start()

    def _append_log_threadsafe(self, message: str):
        self.after(0, lambda: self._append_log(message))

    def _append_log(self, message: str):
        from datetime import datetime
        now = datetime.now().strftime("%H:%M:%S")
        entry = f"[{now}] {message}\n"
        self.txt_log.insert("end", entry)
        self.txt_log.see("end")

_SINGLE_INSTANCE_MUTEX = None

def _acquire_single_instance() -> bool:
    """Satu client per sesi user Windows.

    HKLM Run + shortcut/entri lama bisa meluncurkan client dua kali di sesi
    yang sama; yang kedua keluar. Sesi user lain tetap boleh jalan sendiri.
    Mutex Local\\ = per sesi. Sesudah update, instance baru menunggu sebentar
    instance lama keluar sebelum menyerah.
    """
    global _SINGLE_INSTANCE_MUTEX
    try:
        import ctypes
        import time as _time
        kernel32 = ctypes.windll.kernel32
        for _ in range(24):
            handle = kernel32.CreateMutexW(None, False, r"Local\RemotePCWebMonitorClient")
            if not handle:
                return True  # gagal membuat mutex: jangan halangi client jalan
            if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
                _SINGLE_INSTANCE_MUTEX = handle
                return True
            kernel32.CloseHandle(handle)
            _time.sleep(0.5)
        return False
    except Exception:
        return True


def run_client_gui():
    if len(sys.argv) >= 3 and sys.argv[1] == "--banner":
        show_banner_window(sys.argv[2][:500])
        return
    args = [a.lower() for a in sys.argv[1:]]
    minimized_flags = {"--minimized", "-minimized", "/minimized", "--tray", "-tray", "--hidden", "-hidden", "-m"}
    start_minimized = any(flag in args for flag in minimized_flags)

    # Penanda dari Updater: aplikasi baru saja diperbarui dan harus mulai di System Tray.
    # (Updater kini meluncurkan ulang lewat explorer.exe tanpa argumen - persis cara
    # ServerAdmin - jadi maksud --minimized disampaikan lewat file penanda ini.)
    if not start_minimized:
        try:
            app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~\\AppData\\Local"))
            flag_path = os.path.join(app_data, "RemotePCWebMonitor", "just_updated_minimized.flag")
            if os.path.exists(flag_path):
                start_minimized = True
                os.remove(flag_path)
        except Exception:
            pass

    if not _acquire_single_instance():
        return  # client sudah jalan di sesi user ini
    app = ClientApp(start_minimized=start_minimized)
    app.mainloop()

if __name__ == "__main__":
    run_client_gui()
