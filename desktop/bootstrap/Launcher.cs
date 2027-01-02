using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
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
    const string Package = "程序包.dat";
    const string Extended = @"\\?\";
    static readonly string Version = Bundle.Sha256.Substring(0, 12);
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
    static readonly Stopwatch Clock = Stopwatch.StartNew();
    static Form window;
    static ProgressBar bar;
    static long next;
    static string home, program, install;
    const string Unpack = "请先把压缩包全部解压，再打开助手。";
    const string ReadOnlyFolder = "这个文件夹不让写入，把助手挪到别的文件夹再打开。";
    const string Incomplete = "助手的文件不全。把压缩包重新解压到这里，再打开一次。";
    const string TooDeep = @"文件夹层级太深，把助手挪到浅一点的位置，比如 D:\掷个大的。";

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
            string launcher = Path.GetFullPath(Assembly.GetExecutingAssembly().Location);
            string folder = Path.GetDirectoryName(launcher);
            if (Below(launcher, Path.GetTempPath()) || Below(launcher, Path.Combine(local, "Temp"))
                || Below(launcher, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Temp")))
                throw new IOException(Unpack);
            program = Path.Combine(folder, "程序文件");
            install = Path.Combine(program, "app", Version);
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
                    CheckWritable(folder);
                    if (Prepare(launcher, Path.Combine(folder, Package), verify))
                        PruneOldVersions();
                }
                finally { gate.ReleaseMutex(); }
            }
            return 0;
        }
        catch (Exception ex)
        {
            string reason = ex is PathTooLongException ? TooDeep :
                ex is UnauthorizedAccessException ? ReadOnlyFolder : ex.Message;
            if (!verify)
                MessageBox.Show(reason == Unpack || reason == TooDeep || reason == ReadOnlyFolder || reason == Incomplete ? reason :
                    "无法完成自检或启动。\n\n" + reason + "\n\n请确认程序已关闭、目录可写且磁盘空间充足。",
                    Name, MessageBoxButtons.OK, MessageBoxIcon.Error);
            else Console.Error.WriteLine(reason);
            return 1;
        }
        finally { if (window != null) window.Dispose(); }
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle handle,
        int infoClass, ref byte delete, int size);

    // Delete on close by handle, never by reopening a path that could now
    // contain a different package. A read-only archive can simply stay put.
    static bool DeleteOnClose(FileStream file, bool delete)
    {
        byte flag = (byte)(delete ? 1 : 0);
        return SetFileInformationByHandle(file.SafeFileHandle, 4, ref flag, 1); // FileDispositionInfo
    }

    static FileStream OpenPackage(string path)
    {
        if (!Exists(path)) return null;
        try
        {
            return new FileStream(path, FileMode.Open, FileSystemRights.Read | FileSystemRights.Delete,
                FileShare.Read, 65536, FileOptions.None);
        }
        catch (UnauthorizedAccessException) { return File.OpenRead(path); }
        catch (IOException) { return File.OpenRead(path); }
    }

    static bool Prepare(string launcher, string package, bool verify)
    {
        using (var input = OpenPackage(package))
        {
            string compact = null;
            if (input != null)
            {
                if (Digest(input) != Bundle.Sha256) throw new InvalidDataException(Incomplete);
                input.Position = 0;
                using (var zip = new ZipArchive(input, ZipArchiveMode.Read, true, Utf8))
                    compact = Verify(zip);
            }
            else Verify(null);
            if (verify)
            {
                if (compact != null) Console.WriteLine(compact);
                return true;
            }
            Directory.CreateDirectory(home);
            var start = new ProcessStartInfo(Path.GetFullPath(Path.Combine(install, Python)),
                "-I -B -X utf8 \"" + Path.GetFullPath(Path.Combine(install, Script)) + "\"");
            start.WorkingDirectory = home;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            // Ignore platform/plugin paths inherited from another Qt app.
            start.EnvironmentVariables["QT_QPA_PLATFORM"] = "windows";
            start.EnvironmentVariables.Remove("QT_PLUGIN_PATH");
            start.EnvironmentVariables.Remove("QT_QPA_PLATFORM_PLUGIN_PATH");
            start.EnvironmentVariables["WUWA_DUEL_LAUNCHER"] = launcher;
            start.EnvironmentVariables.Remove("WUWA_DUEL_READY");
            start.EnvironmentVariables.Remove("WUWA_DUEL_COMPACT");
            if (compact != null) start.EnvironmentVariables["WUWA_DUEL_COMPACT"] = compact;
            string key = @"Local\WuwaBlockDuel.Ready." + Guid.NewGuid().ToString("N");
            using (var ready = input == null ? null : new EventWaitHandle(false, EventResetMode.ManualReset, key))
            {
                if (ready != null) start.EnvironmentVariables["WUWA_DUEL_READY"] = key;
                using (var child = Process.Start(start))
                {
                    if (child == null) throw new IOException("程序未能启动，请重新打开。");
                    if (ready == null) return true;
                    if (window != null) window.Hide();
                    // A second instance can exit with code zero without showing a
                    // new window. Only the new GUI can confirm a working install.
                    long until = Clock.ElapsedMilliseconds + 60000;
                    while (!ready.WaitOne(100))
                    {
                        if (child.HasExited)
                        {
                            if (child.ExitCode == 0) return false;
                            throw new IOException("助手启动失败，已保留程序包，请重新打开。");
                        }
                        if (Clock.ElapsedMilliseconds >= until) return false;
                        Application.DoEvents();
                    }
                    if (child.HasExited) return false;
                    DeleteOnClose(input, true);
                    return true;
                }
            }
        }
    }

    static bool Below(string path, string parent)
    {
        return path.StartsWith(Path.GetFullPath(parent).TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase);
    }

    static void CheckWritable(string folder)
    {
        string probe = Path.Combine(folder, Guid.NewGuid().ToString("N") + ".tmp");
        try
        {
            using (new FileStream(probe, FileMode.CreateNew, FileAccess.Write, FileShare.None, 1,
                                  FileOptions.DeleteOnClose)) { }
        }
        catch (IOException ex)
        {
            if ((ex.HResult & 0xffff) == 19) throw new IOException(ReadOnlyFolder);
            throw;
        }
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
        // Python and its native dependencies still consume ordinary Win32 paths.
        if (install.Length + 1 + name.Length > 259) throw new PathTooLongException();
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
        while (dir != null && dir.Length >= Extended.Length + program.Length && checkedDirs.Add(dir))
        {
            if (Exists(dir) && !Directory.Exists(dir)) throw new IOException("安装目录被同名文件占用。");
            dir = Path.GetDirectoryName(dir);
        }
    }

    static List<string> ActivePrograms()
    {
        var paths = new List<string>();
        foreach (var p in Process.GetProcesses())
        {
            using (p)
            {
                try
                {
                    var module = p.MainModule;
                    if (module != null) paths.Add(module.FileName);
                }
                catch (InvalidOperationException) { }
                catch (System.ComponentModel.Win32Exception) { }
            }
        }
        return paths;
    }

    static bool Running(string directory, List<string> paths)
    {
        return paths.Exists(path => Below(path, directory));
    }

    static bool LocalTree(string directory)
    {
        // Examine each level before descending. Never recurse through a junction,
        // even if it is hidden inside an otherwise genuine old installation.
        foreach (var entry in new DirectoryInfo(directory).EnumerateFileSystemInfos())
        {
            if ((entry.Attributes & FileAttributes.ReparsePoint) != 0) return false;
            if (entry is DirectoryInfo && !LocalTree(entry.FullName)) return false;
        }
        return true;
    }

    static void PruneOldVersions()
    {
        // All cleanup is best effort. An unreadable tree, an open file or a
        // racing antivirus scanner must not interrupt the verified application.
        List<string> paths;
        try { paths = ActivePrograms(); }
        catch (Exception) { return; }
        foreach (string parent in new [] { program, home })
        {
            try
            {
                string root = Path.Combine(parent, "app");
                if (!Exists(parent) || !Exists(root)) continue;
                foreach (string candidate in Directory.GetDirectories(root))
                {
                    try
                    {
                        string path = Path.GetFullPath(candidate);
                        if (!Regex.IsMatch(Path.GetFileName(path), @"\A[0-9a-fA-F]{12}\z")
                            || !String.Equals(Path.GetDirectoryName(path), root, StringComparison.OrdinalIgnoreCase)
                            || String.Equals(path, install, StringComparison.OrdinalIgnoreCase)
                            || !Exists(path) || Running(path, paths) || !LocalTree(path)) continue;
                        Directory.Delete(path, true);
                    }
                    catch (IOException) { }
                    catch (UnauthorizedAccessException) { }
                }
                if (parent == home) Directory.Delete(root, false);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    static Dictionary<string, string> ReadManifest(ZipArchive zip, HashSet<string> dirs)
    {
        Stream manifest;
        if (zip == null)
        {
            string file = StoragePath(Manifest);
            CheckPath(file, dirs);
            if (!Exists(file) || !File.Exists(file)) throw new InvalidDataException(Incomplete);
            manifest = File.OpenRead(file);
        }
        else
        {
            var entry = zip.GetEntry(Manifest);
            if (entry == null) throw new InvalidDataException(Incomplete);
            manifest = entry.Open();
        }
        var hashes = new Dictionary<string, string>(StringComparer.Ordinal);
        using (manifest)
        {
            if (Digest(manifest) != Bundle.ManifestSha256) throw new InvalidDataException(Incomplete);
            // A zip entry is not seekable. The package remains open read-only.
            if (zip == null) manifest.Position = 0;
            using (var reader = new StreamReader(zip == null ? manifest : zip.GetEntry(Manifest).Open(), Utf8, false))
            {
                string line;
                while ((line = reader.ReadLine()) != null)
                {
                    if (!Regex.IsMatch(line, @"^[0-9a-f]{64}  .+$"))
                        throw new InvalidDataException("自检清单格式不正确。");
                    hashes.Add(line.Substring(66), line.Substring(0, 64));
                }
            }
        }
        hashes.Add(Manifest, Bundle.ManifestSha256);
        if (!hashes.ContainsKey(Python) || !hashes.ContainsKey(Script))
            throw new InvalidDataException("程序包缺少必要文件。");
        return hashes;
    }

    static string Verify(ZipArchive zip)
    {
        var dirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var hashes = ReadManifest(zip, dirs);
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (zip != null)
        {
            foreach (var entry in zip.Entries)
            {
                string name = entry.FullName;
                if (name.EndsWith("/", StringComparison.Ordinal) && entry.Length == 0)
                {
                    Validate(name.Substring(0, name.Length - 1));
                    continue;
                }
                if (!names.Add(name) || !hashes.ContainsKey(name))
                    throw new InvalidDataException("程序包与自检清单不符。");
            }
            if (names.Count != hashes.Count) throw new InvalidDataException("清单中存在未打包的程序文件。");
        }
        var missing = new List<ZipArchiveEntry>();
        int count = 0;
        foreach (var item in hashes)
        {
            Validate(item.Key);
            string path = StoragePath(item.Key);
            CheckPath(path, dirs);
            bool matches = Exists(path) && File.Exists(path);
            if (matches && zip != null)
                matches = new FileInfo(path).Length == zip.GetEntry(item.Key).Length;
            if (matches)
                using (var stream = File.OpenRead(path)) matches = Digest(stream) == item.Value;
            if (!matches)
            {
                if (zip == null) throw new InvalidDataException(Incomplete);
                missing.Add(zip.GetEntry(item.Key));
            }
            Progress("正在自检", ++count, hashes.Count);
        }
        if (missing.Count == 0) return null;
        if (Directory.Exists(install) && Running(install, ActivePrograms()))
            throw new IOException("有文件需要修复。请先退出「" + Name + "」，再启动一次。");
        string phase = missing.Count == hashes.Count ? "正在安装" : "正在修复";
        // Publish the manifest last. A killed first installation can resume
        // compression even if every other file was already extracted.
        var manifest = missing.Find(e => e.FullName == Manifest);
        if (manifest != null) missing.Remove(manifest);
        int done = 0;
        foreach (var entry in missing)
        {
            Progress(phase, done++, missing.Count);
            Extract(entry, hashes[entry.FullName]);
        }
        if (missing.Count != 0) Progress(phase, done, missing.Count);
        var candidates = manifest != null ? zip.Entries : (IEnumerable<ZipArchiveEntry>)missing;
        string compact = Compact(candidates);
        if (manifest != null) Extract(manifest, Bundle.ManifestSha256);
        return compact;
    }

    static void Extract(ZipArchiveEntry entry, string hash)
    {
        string file = StoragePath(entry.FullName);
        string folder = Path.GetDirectoryName(file);
        Directory.CreateDirectory(folder);
        string temp = Path.Combine(folder, Guid.NewGuid().ToString("N") + ".tmp");
        try
        {
            using (var stream = entry.Open())
            using (var output = new FileStream(temp, FileMode.CreateNew,
                FileSystemRights.Read | FileSystemRights.Write | FileSystemRights.Delete,
                FileShare.None, 65536, FileOptions.None))
            {
                // Do not strand a large temporary dll on forced shutdown.
                bool pending = DeleteOnClose(output, true);
                stream.CopyTo(output);
                output.Position = 0;
                if (output.Length != entry.Length || Digest(output) != hash)
                    throw new InvalidDataException("解压文件校验失败，请重新获取完整的启动程序。");
                if (pending && !DeleteOnClose(output, false))
                    throw new IOException("无法写入程序文件，请重新打开。");
            }
            if (Exists(file)) File.Replace(temp, file, null);
            else File.Move(temp, file);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    static string Compact(IEnumerable<ZipArchiveEntry> entries)
    {
        const string skip = "已跳过程序压缩，正常启动";
        var files = new List<string>();
        foreach (var entry in entries)
            if (entry.Length >= 512 * 1024 && !Regex.IsMatch(entry.FullName,
                @"\.(gz|zip|woff2|webp|png|jpg|npz)$", RegexOptions.IgnoreCase))
                files.Add(entry.FullName.Replace('/', '\\'));
        if (files.Count == 0) return null;
        try
        {
            var disk = new DriveInfo(Path.GetPathRoot(install));
            if (disk.DriveFormat != "NTFS") return skip + " · " + disk.DriveFormat;
            string tool = Path.Combine(Environment.SystemDirectory, "compact.exe");
            long begin = Clock.ElapsedMilliseconds;
            for (int i = 0; i < files.Count; i += 8)
            {
                Progress("正在安装", i, files.Count);
                var args = new StringBuilder("/c /a /i /q /exe:lzx");
                for (int j = i; j < Math.Min(files.Count, i + 8); j++)
                    args.Append(" \"").Append(files[j]).Append('"');
                var start = new ProcessStartInfo(tool, args.ToString()) {
                    WorkingDirectory = install, UseShellExecute = false, CreateNoWindow = true
                };
                using (var proc = Process.Start(start))
                {
                    if (proc == null) return skip;
                    while (!proc.WaitForExit(100))
                        if (window != null) Application.DoEvents();
                    if (proc.ExitCode != 0) return skip;
                }
            }
            Progress("正在安装", files.Count, files.Count);
            return String.Format("程序压缩完成 · {0} 个文件 · {1:F1} 秒",
                files.Count, (Clock.ElapsedMilliseconds - begin) / 1000.0);
        }
        catch (IOException) { return skip; }
        catch (UnauthorizedAccessException) { return skip; }
        catch (System.ComponentModel.Win32Exception) { return skip; }
        catch (ArgumentException) { return skip; }
    }
}
