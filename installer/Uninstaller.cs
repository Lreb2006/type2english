using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Type2EnglishSetup
{
    internal static class UninstallerProgram
    {
        [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern uint RegisterWindowMessageW(string lpString);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool PostMessageW(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        private static void Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool silent = false;
            foreach (string a in args)
            {
                if (string.Equals(a, "--silent", StringComparison.OrdinalIgnoreCase))
                    silent = true;
            }

            string installDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');

            if (!silent)
            {
                DialogResult res = MessageBox.Show(
                    "确定要卸载 敲敲英语 Type2English 吗？\n\n您的个人翻译历史记录与配置（保存在 AppData）会默认保留。",
                    "卸载 敲敲英语 Type2English",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question
                );
                if (res != DialogResult.Yes)
                    return;
            }

            try
            {
                uint wmQuit = RegisterWindowMessageW("WM_Type2English_Quit_v4");
                if (wmQuit != 0)
                    PostMessageW((IntPtr)0xFFFF, wmQuit, IntPtr.Zero, IntPtr.Zero);
                Thread.Sleep(300);

                foreach (Process p in Process.GetProcessesByName("Type2English"))
                {
                    try { p.Kill(); p.WaitForExit(1500); } catch { }
                }
            }
            catch { }

            // Remove shortcuts only if they point inside installDir
            try
            {
                string desktopLnk = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                    "敲敲英语 Type2English.lnk"
                );
                if (File.Exists(desktopLnk) && ShortcutPointsIntoDir(desktopLnk, installDir))
                    File.Delete(desktopLnk);

                string startMenuDir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                    "敲敲英语 Type2English"
                );
                if (Directory.Exists(startMenuDir))
                {
                    bool ownsStartMenu = false;
                    foreach (string lnk in Directory.GetFiles(startMenuDir, "*.lnk"))
                    {
                        if (ShortcutPointsIntoDir(lnk, installDir))
                        {
                            ownsStartMenu = true;
                            break;
                        }
                    }
                    if (ownsStartMenu)
                        Directory.Delete(startMenuDir, true);
                }
            }
            catch { }

            // Remove registry entries only if they point to this installation
            try
            {
                using (RegistryKey runKey = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
                {
                    if (runKey != null)
                    {
                        string runVal = runKey.GetValue("Type2English") as string;
                        string cleanRun = ExtractExecutablePath(runVal);
                        if (string.IsNullOrEmpty(cleanRun) || PathIsInsideDir(cleanRun, installDir))
                            runKey.DeleteValue("Type2English", false);
                    }
                }
            }
            catch { }

            try
            {
                bool shouldDeleteUninstall = false;
                using (RegistryKey uKey = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Type2English", false))
                {
                    if (uKey != null)
                    {
                        string loc = uKey.GetValue("InstallLocation") as string;
                        shouldDeleteUninstall = string.IsNullOrEmpty(loc) || PathsEqualOrInside(loc, installDir);
                    }
                }
                if (shouldDeleteUninstall)
                    Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Type2English", false);
            }
            catch { }

            // Schedule self-deletion of installation directory
            try
            {
                string cmdArgs = "/c ping 127.0.0.1 -n 2 >nul & rmdir /s /q \"" + installDir + "\"";
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", cmdArgs);
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                psi.UseShellExecute = false;
                psi.WorkingDirectory = Path.GetTempPath();
                Process.Start(psi);
            }
            catch { }

            if (!silent)
            {
                MessageBox.Show("敲敲英语 Type2English 已成功卸载。", "卸载完成", MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        }

        private static string ExtractExecutablePath(string commandLine)
        {
            if (string.IsNullOrWhiteSpace(commandLine))
                return "";
            string trimmed = commandLine.Trim();
            if (trimmed.StartsWith("\""))
            {
                int endQuote = trimmed.IndexOf('"', 1);
                if (endQuote > 1)
                    return trimmed.Substring(1, endQuote - 1).Trim();
            }
            int exeIdx = trimmed.IndexOf(".exe", StringComparison.OrdinalIgnoreCase);
            if (exeIdx > 0)
                return trimmed.Substring(0, exeIdx + 4).Trim();
            int firstSpace = trimmed.IndexOf(' ');
            return firstSpace > 0 ? trimmed.Substring(0, firstSpace).Trim() : trimmed;
        }

        private static bool PathIsInsideDir(string candidatePath, string dirPath)
        {
            if (string.IsNullOrWhiteSpace(candidatePath) || string.IsNullOrWhiteSpace(dirPath))
                return false;
            try
            {
                string fullCandidate = Path.GetFullPath(candidatePath.Trim());
                string fullDir = Path.GetFullPath(dirPath.Trim()).TrimEnd('\\') + "\\";
                return fullCandidate.StartsWith(fullDir, StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }

        private static bool PathsEqualOrInside(string candidatePath, string dirPath)
        {
            if (string.IsNullOrWhiteSpace(candidatePath) || string.IsNullOrWhiteSpace(dirPath))
                return false;
            try
            {
                string a = Path.GetFullPath(candidatePath.Trim()).TrimEnd('\\');
                string b = Path.GetFullPath(dirPath.Trim()).TrimEnd('\\');
                if (string.Equals(a, b, StringComparison.OrdinalIgnoreCase))
                    return true;
                return a.StartsWith(b + "\\", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }

        private static bool ShortcutPointsIntoDir(string lnkPath, string installDir)
        {
            try
            {
                Type shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType == null) return false;
                object shell = Activator.CreateInstance(shellType);
                object shortcut = shellType.InvokeMember(
                    "CreateShortcut",
                    BindingFlags.InvokeMethod,
                    null,
                    shell,
                    new object[] { lnkPath }
                );
                if (shortcut == null) return false;
                object targetObj = shortcut.GetType().InvokeMember(
                    "TargetPath",
                    BindingFlags.GetProperty,
                    null,
                    shortcut,
                    null
                );
                string target = targetObj as string;
                return PathIsInsideDir(target, installDir);
            }
            catch
            {
                return false;
            }
        }
    }
}
