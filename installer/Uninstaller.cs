using System;
using System.Diagnostics;
using System.IO;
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

            // Remove shortcuts
            try
            {
                string desktopLnk = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                    "敲敲英语 Type2English.lnk"
                );
                if (File.Exists(desktopLnk)) File.Delete(desktopLnk);

                string startMenuDir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                    "敲敲英语 Type2English"
                );
                if (Directory.Exists(startMenuDir)) Directory.Delete(startMenuDir, true);
            }
            catch { }

            // Remove registry entries
            try
            {
                using (RegistryKey runKey = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
                {
                    if (runKey != null) runKey.DeleteValue("Type2English", false);
                }
            }
            catch { }

            try
            {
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
    }
}
