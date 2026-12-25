using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;

namespace RemoteWebMonitor
{
    class Updater
    {
        [STAThread]
        static void Main(string[] args)
        {
            // Mode instalasi semua-user: dijalankan tugas terjadwal SYSTEM,
            // memasang update yang diminta client user biasa ke Program Files.
            if (args.Length >= 1 && args[0] == "--apply-request")
            {
                ApplyMachineUpdateRequest();
                return;
            }
            // Penggunaan: Updater.exe <PID_PROSES_LAMA> <PATH_FILE_BARU> <PATH_FILE_TARGET> [ARGUMEN_TAMBAHAN]
            if (args.Length < 3)
            {
                return;
            }

            try
            {
                // 1. Bersihkan variabel lingkungan PyInstaller warisan dari memori saat ini
                Environment.SetEnvironmentVariable("_MEIPASS2", null);
                Environment.SetEnvironmentVariable("_MEIPASS", null);
                Environment.SetEnvironmentVariable("PYTHONHOME", null);
                Environment.SetEnvironmentVariable("PYTHONPATH", null);

                // 1b. Arahkan folder ekstraksi PyInstaller (folder _MEI) milik aplikasi baru
                // ke folder aplikasi sendiri, BUKAN %TEMP% Windows - folder Temp kerap
                // dibersihkan utilitas/antivirus di tengah aplikasi mulai, yang membuat
                // python311.dll "could not be found" (kasus LAB24/LAB19/LAB6, Des 2026).
                try
                {
                    string appTemp = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                        "RemotePCWebMonitor", "Temp");
                    Directory.CreateDirectory(appTemp);
                    Environment.SetEnvironmentVariable("TMP", appTemp);
                    Environment.SetEnvironmentVariable("TEMP", appTemp);
                }
                catch { }

                // args[0] boleh berisi beberapa PID dipisah koma: PID utama (proses aplikasi,
                // ditunggu lalu dibunuh bila macet) diikuti PID induk bootloader PyInstaller
                // yang HANYA ditunggu selesai membersihkan folder _MEI lamanya - tidak dibunuh.
                string[] pidParts = (args[0] ?? "").Split(',');
                int oldPid;
                int.TryParse(pidParts.Length > 0 ? pidParts[0] : "", out oldPid);
                List<int> waitOnlyPids = new List<int>();
                for (int i = 1; i < pidParts.Length; i++)
                {
                    int p;
                    if (int.TryParse(pidParts[i], out p) && p > 0 && p != oldPid)
                    {
                        waitOnlyPids.Add(p);
                    }
                }
                string newFile = args[1];
                string targetFile = args[2];
                string extraArgs = args.Length > 3 ? args[3] : "";

                // 2. Tunggu proses aplikasi lama benar-benar mati dan melepaskan file lock
                if (oldPid > 0)
                {
                    try
                    {
                        Process proc = Process.GetProcessById(oldPid);
                        if (!proc.HasExited)
                        {
                            if (!proc.WaitForExit(4000))
                            {
                                proc.Kill();
                                proc.WaitForExit(1000);
                            }
                        }
                    }
                    catch
                    {
                        // Proses mungkin sudah keluar
                    }
                }

                // Tunggu induk bootloader PyInstaller selesai membersihkan folder _MEI lama,
                // agar exe baru tidak mulai saat folder temp lama masih dibongkar (penyebab
                // error "Failed to load Python DLL ... _MEI... could not be found").
                foreach (int wp in waitOnlyPids)
                {
                    try
                    {
                        Process bp = Process.GetProcessById(wp);
                        if (!bp.HasExited)
                        {
                            bp.WaitForExit(3000);
                        }
                    }
                    catch
                    {
                        // Proses induk mungkin sudah keluar
                    }
                }

                // Beri jeda ekstra agar Windows OS melepaskan handle DLL/file sepenuhnya
                Thread.Sleep(800);

                // 3. Loop menyalin file baru menimpa file lama (hingga 10 kali retry)
                bool success = false;
                for (int i = 0; i < 10; i++)
                {
                    try
                    {
                        if (File.Exists(newFile))
                        {
                            File.Copy(newFile, targetFile, true);
                            success = true;
                            break;
                        }
                    }
                    catch
                    {
                        Thread.Sleep(800);
                    }
                }

                // 4. Hapus file unduhan sementara setelah berhasil disalin
                if (success)
                {
                    try
                    {
                        if (File.Exists(newFile))
                        {
                            File.Delete(newFile);
                        }
                    }
                    catch { }

                    // 5. Jalankan aplikasi baru - SELALU lewat explorer.exe (shell Windows),
                    // untuk client maupun server. Cabang lama client (jalan langsung dengan
                    // argumen --minimized) mewarisi lingkungan proses Updater dan terbukti
                    // gagal membuka aplikasi di beberapa PC lab (error Python DLL), sementara
                    // jalur explorer ala ServerAdmin selalu mulus.
                    // Argumen --minimized tidak bisa diteruskan lewat explorer, jadi ditulis
                    // sebagai file penanda yang dibaca ClientAgent saat mulai.
                    try
                    {
                        if (!string.IsNullOrEmpty(extraArgs) && extraArgs.Contains("minimized"))
                        {
                            string flagDir = Path.Combine(
                                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                "RemotePCWebMonitor");
                            Directory.CreateDirectory(flagDir);
                            File.WriteAllText(Path.Combine(flagDir, "just_updated_minimized.flag"), "1");
                        }
                    }
                    catch { }

                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = "explorer.exe";
                    psi.Arguments = "\"" + targetFile + "\"";
                    psi.UseShellExecute = false;
                    Process.Start(psi);
                }
            }
            catch { }
        }
        // ---- Update level mesin (semua user) ----
        // Client user biasa menulis request.json di folder update bersama dan
        // menjalankan tugas SYSTEM ini. File baru HANYA dipasang bila SHA-256-nya
        // persis digest resmi ClientAgent.exe pada rilis GitHub versi itu, jadi
        // user biasa tidak bisa menitipkan exe sembarang untuk dipasang SYSTEM.
        static string JsonField(string json, string field)
        {
            Match m = Regex.Match(json ?? "", "\"" + field + "\"\\s*:\\s*\"([^\"]*)\"");
            return m.Success ? m.Groups[1].Value : "";
        }

        static string OfficialClientDigest(string version)
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (WebClient wc = new WebClient())
            {
                wc.Headers.Add("User-Agent", "RemoteWebMonitor-Updater/1.0");
                wc.Headers.Add("Accept", "application/vnd.github+json");
                string json = wc.DownloadString(
                    "https://api.github.com/repos/wandiapriliyandi/remoteweb/releases/tags/v" + version);
                int nameAt = json.IndexOf("\"name\": \"ClientAgent.exe\"", StringComparison.Ordinal);
                if (nameAt < 0) return "";
                string tail = json.Substring(nameAt, Math.Min(4000, json.Length - nameAt));
                Match m = Regex.Match(tail, "\"digest\": \"sha256:([0-9a-fA-F]{64})\"");
                return m.Success ? m.Groups[1].Value.ToLowerInvariant() : "";
            }
        }

        static string Sha256Hex(string path)
        {
            using (SHA256 sha = SHA256.Create())
            using (FileStream fs = File.OpenRead(path))
            {
                byte[] hash = sha.ComputeHash(fs);
                return BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant();
            }
        }

        static void WriteDoneFlag(string updateDir, string username, string version, bool ok)
        {
            try
            {
                string user = Regex.Replace((username ?? "").ToLowerInvariant(), "[^a-z0-9_-]+", "-").Trim('-');
                if (user.Length == 0) user = "user";
                File.WriteAllText(
                    Path.Combine(updateDir, "done_" + user + ".json"),
                    "{\"version\":\"" + version + "\",\"ok\":" + (ok ? "true" : "false") + "}");
            }
            catch { }
        }

        static void ApplyMachineUpdateRequest()
        {
            string updateDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),
                "RemotePCWebMonitor", "update");
            string requestPath = Path.Combine(updateDir, "request.json");
            string version = "", username = "";
            string renamedOld = "";
            string targetFile = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "ClientAgent.exe");
            try
            {
                string json = File.ReadAllText(requestPath);
                version = JsonField(json, "version");
                username = JsonField(json, "username");
                string newFile = JsonField(json, "new_file").Replace("\\\\", "\\");
                string requestedTarget = JsonField(json, "target_file").Replace("\\\\", "\\");
                if (!Regex.IsMatch(version, "^[0-9]+\\.[0-9]+\\.[0-9]+$")) throw new Exception("versi tidak valid");
                if (!string.Equals(Path.GetFullPath(requestedTarget), Path.GetFullPath(targetFile),
                        StringComparison.OrdinalIgnoreCase)) throw new Exception("target tidak cocok");
                if (!File.Exists(newFile) || !File.Exists(targetFile)) throw new Exception("file tidak ada");

                string official = OfficialClientDigest(version);
                if (official.Length == 0) throw new Exception("digest resmi tidak terbaca");
                if (Sha256Hex(newFile) != official) throw new Exception("hash tidak cocok");

                // Exe lama mungkin sedang jalan di sesi user lain: rename dulu
                // (diizinkan Windows), baru salin file baru ke nama resmi.
                renamedOld = targetFile + ".old_" + DateTime.Now.Ticks.ToString();
                File.Move(targetFile, renamedOld);
                try
                {
                    File.Copy(newFile, targetFile, false);
                }
                catch
                {
                    if (!File.Exists(targetFile) && File.Exists(renamedOld)) File.Move(renamedOld, targetFile);
                    throw;
                }
                try { File.Delete(newFile); } catch { }
                try { File.Delete(requestPath); } catch { }
                WriteDoneFlag(updateDir, username, version, true);
            }
            catch
            {
                WriteDoneFlag(updateDir, username, version, false);
            }
        }

    }
}