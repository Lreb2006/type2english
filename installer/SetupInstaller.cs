using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Type2EnglishSetup
{
    public sealed class SetupForm : Form
    {
        private const string AppDisplayName = "敲敲英语 Type2English";
        private const string AppVersion = "1.2.1";

        private TextBox _txtPath;
        private Button _btnBrowse;
        private CheckBox _chkDesktop;
        private CheckBox _chkStartMenu;
        private CheckBox _chkAutoStart;
        private CheckBox _chkLaunch;
        private ProgressBar _progress;
        private Label _lblStatus;
        private Button _btnInstall;
        private Button _btnCancel;

        public SetupForm()
        {
            Text = AppDisplayName + " v" + AppVersion + " 安装向导";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = true;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(246, 248, 252);
            Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Regular);
            AutoScaleMode = AutoScaleMode.Font;
            ClientSize = new Size(520, 412);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            BuildUI();
        }

        private void BuildUI()
        {
            Label lblTitle = new Label();
            lblTitle.Text = AppDisplayName;
            lblTitle.Font = new Font("Microsoft YaHei UI", 15f, FontStyle.Bold);
            lblTitle.ForeColor = Color.FromArgb(15, 23, 42);
            lblTitle.Location = new Point(24, 18);
            lblTitle.AutoSize = true;
            Controls.Add(lblTitle);

            Label lblSub = new Label();
            lblSub.Text = "Windows 极简亚克力实时打字翻译与语法伴侣  ·  v" + AppVersion;
            lblSub.Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Regular);
            lblSub.ForeColor = Color.FromArgb(100, 116, 139);
            lblSub.Location = new Point(26, 50);
            lblSub.AutoSize = true;
            Controls.Add(lblSub);

            Panel card = new Panel();
            card.BackColor = Color.White;
            card.Location = new Point(24, 82);
            card.Size = new Size(472, 260);
            card.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(Color.FromArgb(226, 232, 240), 1f))
                {
                    e.Graphics.DrawRectangle(pen, 0, 0, card.Width - 1, card.Height - 1);
                }
            };
            Controls.Add(card);

            Label lblDir = new Label();
            lblDir.Text = "安装目录";
            lblDir.ForeColor = Color.FromArgb(51, 65, 85);
            lblDir.Location = new Point(18, 16);
            lblDir.AutoSize = true;
            card.Controls.Add(lblDir);

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Programs",
                "Type2English"
            );

            _txtPath = new TextBox();
            _txtPath.Text = defaultDir;
            _txtPath.Location = new Point(18, 40);
            _txtPath.Size = new Size(346, 26);
            card.Controls.Add(_txtPath);

            _btnBrowse = new Button();
            _btnBrowse.Text = "浏览...";
            _btnBrowse.Location = new Point(372, 39);
            _btnBrowse.Size = new Size(80, 27);
            _btnBrowse.FlatStyle = FlatStyle.System;
            _btnBrowse.Click += OnBrowseClicked;
            card.Controls.Add(_btnBrowse);

            _chkDesktop = new CheckBox();
            _chkDesktop.Text = "创建桌面快捷方式（敲敲英语 Type2English）";
            _chkDesktop.Checked = true;
            _chkDesktop.Location = new Point(18, 82);
            _chkDesktop.AutoSize = true;
            card.Controls.Add(_chkDesktop);

            _chkStartMenu = new CheckBox();
            _chkStartMenu.Text = "创建开始菜单快捷方式与卸载入口";
            _chkStartMenu.Checked = true;
            _chkStartMenu.Location = new Point(18, 110);
            _chkStartMenu.AutoSize = true;
            card.Controls.Add(_chkStartMenu);

            _chkAutoStart = new CheckBox();
            _chkAutoStart.Text = "开机自动启动";
            _chkAutoStart.Checked = false;
            _chkAutoStart.Location = new Point(18, 138);
            _chkAutoStart.AutoSize = true;
            card.Controls.Add(_chkAutoStart);

            _chkLaunch = new CheckBox();
            _chkLaunch.Text = "安装完成后立即启动程序";
            _chkLaunch.Checked = true;
            _chkLaunch.Location = new Point(18, 166);
            _chkLaunch.AutoSize = true;
            card.Controls.Add(_chkLaunch);

            _progress = new ProgressBar();
            _progress.Location = new Point(18, 202);
            _progress.Size = new Size(434, 18);
            _progress.Minimum = 0;
            _progress.Maximum = 100;
            card.Controls.Add(_progress);

            _lblStatus = new Label();
            _lblStatus.Text = "准备就绪，点击「立即安装」开始。";
            _lblStatus.ForeColor = Color.FromArgb(100, 116, 139);
            _lblStatus.Location = new Point(18, 228);
            _lblStatus.Size = new Size(434, 22);
            card.Controls.Add(_lblStatus);

            _btnCancel = new Button();
            _btnCancel.Text = "取消";
            _btnCancel.Location = new Point(312, 358);
            _btnCancel.Size = new Size(86, 34);
            _btnCancel.FlatStyle = FlatStyle.Flat;
            _btnCancel.BackColor = Color.White;
            _btnCancel.ForeColor = Color.FromArgb(15, 23, 42);
            _btnCancel.FlatAppearance.BorderColor = Color.FromArgb(203, 213, 225);
            _btnCancel.Click += delegate { Close(); };
            Controls.Add(_btnCancel);

            _btnInstall = new Button();
            _btnInstall.Text = "立即安装";
            _btnInstall.Location = new Point(406, 358);
            _btnInstall.Size = new Size(90, 34);
            _btnInstall.FlatStyle = FlatStyle.Flat;
            _btnInstall.BackColor = Color.FromArgb(15, 23, 42);
            _btnInstall.ForeColor = Color.White;
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.Click += OnInstallClicked;
            Controls.Add(_btnInstall);
        }

        private void OnBrowseClicked(object sender, EventArgs e)
        {
            using (FolderBrowserDialog dlg = new FolderBrowserDialog())
            {
                dlg.Description = "选择 敲敲英语 Type2English 安装目录";
                dlg.SelectedPath = _txtPath.Text;
                if (dlg.ShowDialog(this) == DialogResult.OK && !string.IsNullOrWhiteSpace(dlg.SelectedPath))
                {
                    string sel = dlg.SelectedPath.TrimEnd('\\');
                    if (!sel.EndsWith("Type2English", StringComparison.OrdinalIgnoreCase))
                        sel = Path.Combine(sel, "Type2English");
                    _txtPath.Text = sel;
                }
            }
        }

        private async void OnInstallClicked(object sender, EventArgs e)
        {
            string targetDir = (_txtPath.Text ?? "").Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show("请选择有效的安装目录。", "提示", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _btnInstall.Enabled = false;
            _btnBrowse.Enabled = false;
            _txtPath.Enabled = false;
            _btnCancel.Enabled = false;

            bool makeDesktop = _chkDesktop.Checked;
            bool makeStartMenu = _chkStartMenu.Checked;
            bool autoStart = _chkAutoStart.Checked;
            bool launchAfter = _chkLaunch.Checked;

            try
            {
                await Task.Run(delegate
                {
                    SetupRunner.Install(
                        targetDir,
                        makeDesktop,
                        makeStartMenu,
                        autoStart,
                        launchAfter,
                        delegate(int pct, string msg)
                        {
                            BeginInvoke((MethodInvoker)delegate
                            {
                                _progress.Value = Math.Max(0, Math.Min(100, pct));
                                _lblStatus.Text = msg;
                            });
                        }
                    );
                });

                _progress.Value = 100;
                _lblStatus.Text = "安装完成！";
                _lblStatus.ForeColor = Color.FromArgb(5, 150, 105);
                if (!launchAfter)
                {
                    MessageBox.Show("敲敲英语 Type2English v" + AppVersion + " 安装完成。", "安装成功", MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
                Close();
            }
            catch (Exception ex)
            {
                _lblStatus.Text = "安装失败：" + ex.Message;
                _lblStatus.ForeColor = Color.FromArgb(220, 38, 38);
                _btnInstall.Enabled = true;
                _btnBrowse.Enabled = true;
                _txtPath.Enabled = true;
                _btnCancel.Enabled = true;
                MessageBox.Show("安装过程中出现错误：\n" + ex.Message, "安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }

    internal static class SetupRunner
    {
        [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern uint RegisterWindowMessageW(string lpString);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool PostMessageW(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        public static void Install(
            string targetDir,
            bool makeDesktop,
            bool makeStartMenu,
            bool autoStart,
            bool launchAfter,
            Action<int, string> onProgress
        )
        {
            if (onProgress != null) onProgress(5, "正在关闭运行中的旧版本...");
            try
            {
                uint wmQuit = RegisterWindowMessageW("WM_Type2English_Quit_v4");
                if (wmQuit != 0)
                    PostMessageW((IntPtr)0xFFFF, wmQuit, IntPtr.Zero, IntPtr.Zero);
                Thread.Sleep(350);

                foreach (Process p in Process.GetProcessesByName("Type2English"))
                {
                    try { p.Kill(); p.WaitForExit(2000); } catch { }
                }
            }
            catch { }

            Directory.CreateDirectory(targetDir);

            Assembly asm = Assembly.GetExecutingAssembly();
            string resName = null;
            foreach (string name in asm.GetManifestResourceNames())
            {
                if (name.EndsWith("payload.zip", StringComparison.OrdinalIgnoreCase))
                {
                    resName = name;
                    break;
                }
            }
            if (resName == null)
                throw new InvalidOperationException("安装包内嵌资源 payload.zip 缺失。");

            long totalBytes = 0;
            using (Stream stream = asm.GetManifestResourceStream(resName))
            using (ZipArchive zip = new ZipArchive(stream, ZipArchiveMode.Read))
            {
                int total = Math.Max(1, zip.Entries.Count);
                int done = 0;
                string rootFull = Path.GetFullPath(targetDir).TrimEnd('\\') + "\\";

                foreach (ZipArchiveEntry entry in zip.Entries)
                {
                    string rel = entry.FullName.Replace('/', '\\');
                    string outPath = Path.GetFullPath(Path.Combine(targetDir, rel));
                    if (!outPath.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase))
                        continue;

                    if (string.IsNullOrEmpty(entry.Name))
                    {
                        Directory.CreateDirectory(outPath);
                    }
                    else
                    {
                        Directory.CreateDirectory(Path.GetDirectoryName(outPath));
                        entry.ExtractToFile(outPath, true);
                        totalBytes += entry.Length;
                    }
                    done++;
                    if (done % 12 == 0 || done == total)
                    {
                        int pct = 10 + (int)(75.0 * done / total);
                        if (onProgress != null) onProgress(pct, "正在解压文件 (" + done + "/" + total + ")...");
                    }
                }
            }

            string exePath = Path.Combine(targetDir, "Type2English.exe");
            string icoPath = Path.Combine(targetDir, "_internal", "assets", "app_icon.ico");
            if (!File.Exists(icoPath))
                icoPath = exePath;

            if (onProgress != null) onProgress(90, "正在创建快捷方式与系统注册信息...");
            if (makeDesktop)
            {
                string desktopLnk = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                    "敲敲英语 Type2English.lnk"
                );
                CreateShortcut(desktopLnk, exePath, targetDir, icoPath, "敲敲英语 Type2English");
            }

            if (makeStartMenu)
            {
                string smDir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                    "敲敲英语 Type2English"
                );
                Directory.CreateDirectory(smDir);
                CreateShortcut(Path.Combine(smDir, "敲敲英语 Type2English.lnk"), exePath, targetDir, icoPath, "敲敲英语 Type2English");
                string uninst = Path.Combine(targetDir, "Uninstall.exe");
                if (File.Exists(uninst))
                    CreateShortcut(Path.Combine(smDir, "卸载 敲敲英语.lnk"), uninst, targetDir, icoPath, "卸载 敲敲英语 Type2English");

                RegisterUninstall(targetDir, exePath, uninst, icoPath, (int)(totalBytes / 1024));
            }

            try
            {
                using (RegistryKey runKey = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
                {
                    if (runKey != null)
                    {
                        if (autoStart)
                            runKey.SetValue("Type2English", "\"" + exePath + "\" --autostart");
                        else
                            runKey.DeleteValue("Type2English", false);
                    }
                }
            }
            catch { }

            if (onProgress != null) onProgress(100, "安装完成！");

            if (launchAfter && File.Exists(exePath))
            {
                ProcessStartInfo psi = new ProcessStartInfo(exePath);
                psi.WorkingDirectory = targetDir;
                psi.UseShellExecute = true;
                Process.Start(psi);
            }
        }

        private static void RegisterUninstall(string targetDir, string exePath, string uninstPath, string icoPath, int sizeKb)
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\Type2English"))
                {
                    if (key == null) return;
                    key.SetValue("DisplayName", "敲敲英语 Type2English");
                    key.SetValue("DisplayVersion", "1.2.1");
                    key.SetValue("Publisher", "Lreb2006");
                    key.SetValue("DisplayIcon", icoPath);
                    key.SetValue("InstallLocation", targetDir);
                    key.SetValue("UninstallString", "\"" + uninstPath + "\"");
                    key.SetValue("QuietUninstallString", "\"" + uninstPath + "\" --silent");
                    key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    key.SetValue("EstimatedSize", Math.Max(1024, sizeKb), RegistryValueKind.DWord);
                }
            }
            catch { }
        }

        private static void CreateShortcut(string lnkPath, string targetPath, string workDir, string iconPath, string desc)
        {
            try
            {
                Type shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType == null) return;
                object shell = Activator.CreateInstance(shellType);
                object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
                Type scType = shortcut.GetType();
                scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { targetPath });
                scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workDir });
                scType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { iconPath });
                scType.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { desc });
                scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
            }
            catch { }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }

            bool silent = false;
            bool noShortcuts = false;
            bool noLaunch = false;
            string customDir = null;

            foreach (string a in args)
            {
                if (string.Equals(a, "--silent", StringComparison.OrdinalIgnoreCase))
                    silent = true;
                else if (string.Equals(a, "--no-shortcuts", StringComparison.OrdinalIgnoreCase))
                    noShortcuts = true;
                else if (string.Equals(a, "--no-launch", StringComparison.OrdinalIgnoreCase))
                    noLaunch = true;
                else if (a.StartsWith("--dir=", StringComparison.OrdinalIgnoreCase))
                    customDir = a.Substring(6).Trim('"');
            }

            if (silent)
            {
                string dir = !string.IsNullOrWhiteSpace(customDir)
                    ? customDir
                    : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Type2English");
                Install(dir, !noShortcuts, !noShortcuts, false, !noLaunch, null);
                return 0;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
            return 0;
        }
    }
}
