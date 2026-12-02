# 敲敲英语 Type2English

Windows 极简亚克力白色磨砂毛玻璃实时打字翻译与语法伴侣——你在微信、飞书、浏览器或 IDE 中照常中文打字，悬浮窗会同步译出地道英文、标注句法成分与从句词组，并支持点击查词与近义词替换。

![工作流总览](docs/images/workflow_banner.png)

---

## 直接下载安装（免配置环境 · Windows / macOS）

前往 **[Releases 页面](https://github.com/Lreb2006/type2english/releases/latest)** 下载对应系统安装包：

| 平台 | 推荐安装包 | 说明 |
| :--- | :--- | :--- |
| **Windows 10/11 (推荐)** | `Type2English-Setup-v1.1.1-win64.exe` | 图形化向导一键安装，自动创建桌面快捷方式与开始菜单（支持内置卸载、开机自启与一键热更新） |
| **Windows 绿色免安装版** | `Type2English-Portable-v1.1.1-win64.zip` | 解压即用（数据与配置保存在当前目录 `data/`，支持应用内热更新） |
| **macOS (Apple Silicon / Intel)** | `Type2English-v1.1.1-macOS.zip` | 解压后双击运行 `双击安装_Mac.command`，自动在 `~/Applications/` 生成应用并支持热更新 |

> **提示**：macOS 首次使用全局输入监听时，请在「系统设置 → 隐私与安全性 → 辅助功能」中允许 `敲敲英语` / `Python`。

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

## 安装与运行

### 环境要求
- Windows 10 / Windows 11（推荐 Win11 原生亚克力磨砂）或 macOS 12+（Apple Silicon / Intel）
- 从源码运行需 Python 3.10+；下载 Release 安装包则免配环境

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 启动程序

```bash
python main.py
```

或直接双击项目根目录的 `启动敲敲英语.bat`。首次启动会自动在后台预热连接并准备本地 `averaged_perceptron_tagger_eng` 词性标注包。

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
