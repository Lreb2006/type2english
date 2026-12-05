# 敲敲英语 Type2English

Windows 极简亚克力白色磨砂毛玻璃实时打字翻译与语法伴侣——你在微信、飞书、浏览器或 IDE 中照常中文打字，悬浮窗会同步译出地道英文、标注句法成分与从句词组，并支持点击查词与近义词替换。

![工作流总览](docs/images/workflow_banner.png)

---

## 直接下载安装（Windows / macOS）

前往 **[Releases 页面](https://github.com/Lreb2006/type2english/releases/latest)** 下载对应版本的安装包：

| 适用对象 / 平台 | 推荐安装包 | 运行方式与说明 |
| :--- | :--- | :--- |
| **Windows 10/11 安装版（推荐）** | `Type2English-Setup-v1.2.1-win64.exe` | 内置纯净 CPython 3.12 + PySide6-Essentials（约 40.8 MiB，免装 Python，图形化向导安装，支持开机自启、内置卸载与应用内热更新） |
| **Windows 绿色免安装版** | `Type2English-Portable-v1.2.1-win64.zip` | 解压即用（数据与配置保存在解压目录 `data/`，支持应用内与托盘一键开关开机自启、应用内热更新） |
| **macOS 独立应用（Apple Silicon）** | `Type2English-v1.2.1-macos-arm64.dmg` | **需在 macOS M 系列构建并签名/公证后提供**：拖入「应用程序」即用，内置 Python / PySide6 / Qt 插件 / 词性标注数据，无需 Homebrew 或 pip |
| **macOS 独立应用（Intel）** | `Type2English-v1.2.1-macos-x86_64.dmg` | **需在 macOS Intel 构建并签名/公证后提供**：适用 macOS 12+ x86_64，拖入「应用程序」即用 |
| **开发者源码包（Windows / macOS）** | `Type2English-Source-v1.2.1.zip` | 适合开发者或自行从源码运行：需本机已安装 **Python 3.10–3.12** 且**联网安装依赖**；Mac 解压后可双击 `双击安装_Mac.command` 自动建虚拟环境启动 |

> **macOS 首次启动与版本升级说明**：
> - 首次使用全局输入监听时，若未授权「辅助功能」，悬浮窗会直接提示并带有 **「前往开启辅助功能权限」** 按钮；在系统设置勾选后软件会自动恢复监听，无需重启。
> - **v1.1.1 Mac 旧版用户迁移**：旧版源码方式部署在 `~/Library/Application Support/Type2English/app`。升级到独立 `.dmg` 后，程序会自动迁移原 `app/data/` 下的 `config.json` 与 `history.db` 到 `~/Library/Application Support/Type2English/data/`，不会丢失历史记录与设置。
> - 在线翻译、在线查词与 Edge-TTS 语音朗读均需联网；本地语法拆解使用内置 `averaged_perceptron_tagger_eng` 模型可完全离线运行。

### 跨平台适配与验证范围说明
- **Windows (win64)**：已完成真实打包、纯净隔离环境启动、`--self-check`、悬浮窗、系统托盘、UIA 中文捕获、断句、在线翻译、离线词性标注、TTS 与安装/卸载全流程实测。
- **macOS (arm64 / x86_64)**：已补齐独立 `.app`/`.dmg` 打包与 Apple Developer ID 签名/公证脚本、前台应用排除（`ignored_processes`）、`AXSubrole` 密码框与 `IsSecureEventInputEnabled` 拦截、辅助功能引导与自动恢复、`arm64`/`x86_64` Objective-C ABI 修复及 DMG 升级引导；因当前构建环境为 Windows 宿主机，macOS 真实图形桌面端与 Apple 公证流程需在 macOS 机器上运行 `scripts/build_macos_dmg.sh` 完成构建与桌面实测。

---

## 界面与功能图示

### 1. 实时亚克力白色磨砂 + 语法自动拆解
译出英文后，自动用本地词性标注器与句法分析器标出 **主语 / 谓语 / 宾语 / 补语 / 定语 / 状语 / 连词**，并用虚线与实线标出 **定语从句 / 状语从句 / 名词性从句** 及常用 **词组搭配**。

![亚克力毛玻璃与语法拆解](docs/images/acrylic_grammar.png)

### 2. 点词查词典 + 近义词一键替换
点击译文中的任意英文单词，即可展开内嵌词典抽屉（音标、单词发音、多条释义与词形变化）；点击下方近义词标签会按原词时态、单复数与大小写**自动变形替换进原句**并复制到剪贴板。

![点词查词与近义词替换](docs/images/word_dictionary_synonyms.png)

### 3. 滚轮历史回溯与极简设置
鼠标滚轮上滑即可查看历史已确认的多行长句（点击任意历史句子可重新载入主区查看语法/查词/复制），右上角齿轮可打开单页设置。

<table>
  <tr>
    <td align="center" width="52%">
      <img src="docs/images/history_multiline.png" alt="多行历史记录" width="100%"/>
      <br/><sub>滚轮上滑查看完整多行历史记录</sub>
    </td>
    <td align="center" width="48%">
      <img src="docs/images/settings_panel.png" alt="极简设置面板" width="100%"/>
      <br/><sub>翻译接口、断句热键、语法标注开关</sub>
    </td>
  </tr>
</table>

---

## 核心特性

- **单窗口极简设计**：平时收起为屏幕角落 `40×40` 亚克力小徽标，打字即现、不抢焦点（`WS_EX_NOACTIVATE`），拖动到左/右/上屏幕边缘可贴边自动收起，支持点击「图钉」置顶常驻（开启置顶后不会贴边自动收起）。
- **两阶段实时监听 & 双模式断句**：
  1. 敲键瞬间唤醒浮窗，同步中文输入并在句尾显示呼吸状等待黑点（完整保留多行输入、防误吞前半句）；
  2. 停顿 `0.45s` 后通过持久化 Keep-Alive 谷歌翻译接口（热连接 ~300ms）实时输出英文，且支持长句动态自适应高度；
  3. 设置支持选择 **「自动 + 手动断句」** 或 **「仅手动断句（只按快捷键 `Alt+Z` 或「断句」按钮）」**；确认后**当前句与语法拆解会一直停留在窗口中**直到你开始敲下一句。
- **跨平台支持（Windows + macOS）**：Windows 下调用 Win11 原生 DWM Acrylic 毛玻璃 + UIA + winmm 朗读；macOS 下原生适配 Quartz 键盘监听 / `AXUIElement` 辅助功能读词 / Vibrancy 磨砂视效与 `afplay` 朗读。
- **语法可视化与词典联动**：内置本地 NLTK 词性标注 + 句法规则（耗时 `<2ms`，零额度消耗）；点击单词在线直连有道词典接口 + Datamuse 获取音标、中文释义与同近义词。
- **Edge-TTS 按需/断句后朗读与 Anki 制卡**：支持点击顶栏 🔊 按需朗读（或开启「确认断句后自动朗读完整英文」），采用原子缓存与序号防串音保护；顶栏一键收藏到 Anki（配合 AnkiConnect 插件 `2055492159`，未打开 Anki 时暂存本地 SQLite 同步队列）。

---

## 技术架构流程图

```mermaid
flowchart LR
    A["全局键盘钩子 WH_KEYBOARD_LL + UIA"] --> B["两阶段断句状态机 SentenceStateMachine"]
    B -->|"打字停顿 / Enter / Alt+Z"| C["极速翻译引擎 Google GTX / v2 / LLM"]
    C --> D["本地句法剖析 NLTK Tagger + 从句词组识别"]
    D --> E["Win11 DWM Acrylic 白色磨砂单浮窗"]
    E -->|"点击单词"| F["词典 + 近义词变形替换"]
    E -->|"朗读 / 收藏"| G["Edge-TTS & SQLite / AnkiConnect"]
```

---

## 源码运行与独立打包复现

### 环境要求
- Windows 10 / Windows 11（推荐 Win11 原生亚克力磨砂）或 macOS 12+（Apple Silicon `arm64` / Intel `x86_64`）
- 从源码运行或执行打包构建需标准 **CPython 3.10–3.12**（推荐使用标准 Python 3.12，不要与 Anaconda 全局环境混用）

### 1. 源码运行

```bash
pip install -r requirements.txt
python main.py
```

或直接双击 Windows 项目根目录的 `启动敲敲英语.bat`（macOS 可运行 `installer/双击安装_Mac.command`）。

### 2. 复现发行版构建

- **Windows 64 位**（使用纯净 CPython 3.12 x64 自动创建隔离构建环境 `.venv-release`，输出到独立 `build/win64-v1.2.1/` 与 `dist/`）：

```powershell
python scripts/build_release.py
```

- **macOS 独立应用与 DMG**（需在 macOS 终端运行；配置签名与公证环境变量时会自动执行 Developer ID 签名、Hardened Runtime、`notarytool` 公证与 `stapler` 装订）：

```bash
# 未设置证书时将生成标记为 UNSIGNED 的本地测试版 DMG
bash scripts/build_macos_dmg.sh

# 公开分发（签名 + 公证 + stapler + spctl 校验）：
export APPLE_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export APPLE_KEYCHAIN_PROFILE="notarytool-profile"
bash scripts/build_macos_dmg.sh
```

---

## 快捷键与手势速查

| 操作 | 作用 |
| :--- | :--- |
| 任意软件正常打字 | 自动呼出白色磨砂浮窗并实时同步输入 |
| `Enter` / `Alt+Z`（或点「断句」） | 确认本句完成、存入历史并在屏保留至下次打字 |
| 点击任意英文单词 | 展开词典面板与可点击的近义词替换标签 |
| 滚轮向上 / 向下 | 展开 / 收起历史已确认句列表（点击可载入主区） |
| 拖至屏幕左 / 右 / 上边缘 | 松手吸附边缘，鼠标移开自动收起、移入滑出 |
| 顶栏图钉按钮 | 切换「置顶常驻」（开启后不自动收起） |
| 右键角落小图标 | 展开翻译窗 / 贴边半隐藏 / 暂停监听 / 打开设置 / 退出 |

### 常见问题：在思源笔记（SiYuan）等 Electron 应用中只显示「正在输入」但看不到句子

- 思源笔记默认以 `--disable-renderer-accessibility` 关闭 Chromium 辅助功能树，导致外部工具只能感知键盘按键，无法读取编辑器文字。
- **开启方法**：在思源笔记中打开 **设置 → 关于 → 开启「辅助功能支持」**，然后**完全退出并重新启动思源笔记**即可正常捕获并翻译输入内容（v1.2.0 起在检测到该情况时也会主动弹出该引导提示）。
