using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]
[assembly: AssemblyTitle(Launcher.Name)]
[assembly: AssemblyProduct(Launcher.Name)]

static class Launcher
{
    internal const string Name = "掷个大的！";
    const string Python = "engine/python/pythonw.exe";
    const string Script = "desktop/app.py";
    const string Manifest = "payload.sha256";
    const string Extended = @"\\?\";
    static readonly string Version = Bundle.Sha256.Substring(0, 12);
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    static readonly Stopwatch Clock = Stopwatch.StartNew();
    static Form window;
    static ProgressBar bar;
    static long next;
    static string home, install;

    [STAThread]
    static int Main(string[] args)
    {
        bool verify = args.Length == 1 && args[0] == "--verify";
        if (args.Length != 0 && !verify) return 2;
        try
        {
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
            if (!verify)
            {
                Application.EnableVisualStyles();
                window = new Form { Text = Name + " · 正在准备", ClientSize = new Size(400, 26),
                    StartPosition = FormStartPosition.CenterScreen, FormBorderStyle = FormBorderStyle.FixedDialog,
                    ControlBox = false, ShowIcon = false };
                bar = new ProgressBar { Dock = DockStyle.Fill, Style = ProgressBarStyle.Marquee };
                window.Controls.Add(bar);
                window.Show();
                Application.DoEvents();
            }
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (String.IsNullOrEmpty(local) || !Regex.IsMatch(local, @"^[A-Za-z]:\\"))
                throw new IOException("无法定位本机用户目录。");
            home = Path.Combine(Path.GetFullPath(local), "WuwaBlockDuel");
            install = Path.Combine(home, "app", Version);
            string key = @"Global\WuwaBlockDuel.Install." + WindowsIdentity.GetCurrent().User.Value;
            using (var gate = new Mutex(false, key))
            {
                try
                {
                    while (!gate.WaitOne(250))
                    {
                        if (Clock.ElapsedMilliseconds > 180000) throw new IOException("另一个窗口仍在准备文件，请稍后重试。");
                        if (window != null) Application.DoEvents();
                    }
                }
                catch (AbandonedMutexException) { }
                try
                {
                    using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload.zip"))
                    {
                        if (input == null || Digest(input) != Bundle.Sha256)
                            throw new InvalidDataException("程序包校验失败，请重新获取完整的启动程序。");
                        input.Position = 0;
                        using (var archive = new ZipArchive(input, ZipArchiveMode.Read, true, Utf8))
                            Verify(archive);
                    }
                    if (!verify)
                    {
                        var start = new ProcessStartInfo(Path.GetFullPath(Path.Combine(install, Python)),
                            "-I -B -X utf8 \"" + Path.GetFullPath(Path.Combine(install, Script)) + "\"");
                        start.WorkingDirectory = home;
                        start.UseShellExecute = false;
                        start.CreateNoWindow = true;
                        // This installation ships only Qt's native Windows backend.
                        // Ignore platform/plugin paths inherited from another Qt app.
                        start.EnvironmentVariables["QT_QPA_PLATFORM"] = "windows";
                        start.EnvironmentVariables.Remove("QT_PLUGIN_PATH");
                        start.EnvironmentVariables.Remove("QT_QPA_PLATFORM_PLUGIN_PATH");
                        start.EnvironmentVariables["WUWA_DUEL_LAUNCHER"] = Assembly.GetExecutingAssembly().Location;
                        using (var child = Process.Start(start))
                            if (child == null) throw new IOException("程序未能启动，请重新打开。");
                    }
                }
                finally { gate.ReleaseMutex(); }
            }
            return 0;
        }
        catch (Exception ex)
        {
            if (!verify)
                MessageBox.Show("无法完成自检或启动。\n\n" + ex.Message +
                    "\n\n请确认程序已关闭、本机目录可写且磁盘空间充足。", Name,
                    MessageBoxButtons.OK, MessageBoxIcon.Error);
            else Console.Error.WriteLine(ex.Message);
            return 1;
        }
        finally { if (window != null) window.Dispose(); }
    }

    static void Progress(string phase, int done, int count)
    {
        if (window == null || (done < count && Clock.ElapsedMilliseconds < next)) return;
        next = Clock.ElapsedMilliseconds + 75;
        window.Text = Name + " · " + phase + " " + done + " / " + count;
        bar.Style = ProgressBarStyle.Continuous;
        bar.Maximum = count;
        bar.Value = done;
        Application.DoEvents();
    }

    static string Digest(Stream stream)
    {
        using (var hash = new SHA256Cng())
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    static void Validate(string name)
    {
        foreach (string part in name.Split('/'))
            if (part.Length == 0 || part.EndsWith(".") || part.EndsWith(" ")
                || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0
                || Regex.IsMatch(part, @"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)", RegexOptions.IgnoreCase))
                throw new InvalidDataException("程序包包含不支持的文件路径。");
        if (!Path.GetFullPath(Path.Combine(install, name)).StartsWith(install + "\\", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("程序文件超出安装目录。");
    }

    static bool Exists(string path)
    {
        try
        {
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("安装目录中存在重定向链接，已停止写入。");
            return true;
        }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }
    }

    // Only after validating and normalizing an archive path may we use the
    // extended Windows form, including for temporary files in deep folders.
    static string StoragePath(string name)
    {
        return Extended + Path.GetFullPath(Path.Combine(install, name));
    }

    static void CheckPath(string file, HashSet<string> checkedDirs)
    {
        string dir = Path.GetDirectoryName(file);
        while (dir != null && dir.Length >= Extended.Length + home.Length && checkedDirs.Add(dir))
        {
            if (Exists(dir) && !Directory.Exists(dir)) throw new IOException("安装目录被同名文件占用。");
            dir = Path.GetDirectoryName(dir);
        }
    }

    static bool Running()
    {
        foreach (var p in Process.GetProcessesByName("pythonw"))
        {
            using (p)
            {
                try
                {
                    if (String.Equals(p.MainModule.FileName, Path.GetFullPath(Path.Combine(install, Python)),
                                      StringComparison.OrdinalIgnoreCase)) return true;
                }
                catch (InvalidOperationException) { }
                catch (System.ComponentModel.Win32Exception) { }
            }
        }
        return false;
    }

    static void Verify(ZipArchive zip)
    {
        var manifest = zip.GetEntry(Manifest);
        if (manifest == null) throw new InvalidDataException("缺少自检清单。");
        var hashes = new Dictionary<string, string>(StringComparer.Ordinal);
        using (var reader = new StreamReader(manifest.Open(), Utf8, false))
        {
            string line;
            while ((line = reader.ReadLine()) != null)
            {
                if (!Regex.IsMatch(line, @"^[0-9a-f]{64}  .+$"))
                    throw new InvalidDataException("自检清单格式不正确。");
                hashes.Add(line.Substring(66), line.Substring(0, 64));
            }
        }
        using (var stream = manifest.Open()) hashes.Add(Manifest, Digest(stream));
        if (!hashes.ContainsKey(Python) || !hashes.ContainsKey(Script))
            throw new InvalidDataException("程序包缺少必要文件。");
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var dirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var missing = new List<ZipArchiveEntry>();
        foreach (var entry in zip.Entries)
        {
            string name = entry.FullName;
            if (name.EndsWith("/", StringComparison.Ordinal) && entry.Length == 0)
            {
                Validate(name.Substring(0, name.Length - 1));
                continue;
            }
            Validate(name);
            if (!names.Add(name) || !hashes.ContainsKey(name))
                throw new InvalidDataException("程序包与自检清单不符。");
            string path = StoragePath(name);
            CheckPath(path, dirs);
            bool matches = Exists(path) && new FileInfo(path).Length == entry.Length;
            if (matches)
                using (var stream = File.OpenRead(path)) matches = Digest(stream) == hashes[name];
            if (!matches) missing.Add(entry);
            Progress("正在自检", names.Count, hashes.Count);
        }
        if (names.Count != hashes.Count) throw new InvalidDataException("清单中存在未打包的程序文件。");
        if (missing.Count == 0) return;
        if (Running()) throw new IOException("有文件需要修复。请先退出「" + Name + "」，再启动一次。");
        string phase = missing.Count == hashes.Count ? "正在安装" : "正在修复";
        int done = 0;
        foreach (var entry in missing)
        {
            Progress(phase, done, missing.Count);
            string file = StoragePath(entry.FullName);
            string folder = Path.GetDirectoryName(file);
            Directory.CreateDirectory(folder);
            string temp = Path.Combine(folder, Guid.NewGuid().ToString("N") + ".tmp");
            try
            {
                using (var stream = entry.Open())
                using (var output = new FileStream(temp, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None))
                {
                    stream.CopyTo(output);
                    output.Position = 0;
                    if (output.Length != entry.Length || Digest(output) != hashes[entry.FullName])
                        throw new InvalidDataException("解压文件校验失败，请重新获取完整的启动程序。");
                }
                if (Exists(file)) File.Replace(temp, file, null);
                else File.Move(temp, file);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
            done++;
        }
        Progress(phase, done, missing.Count);
    }
}
