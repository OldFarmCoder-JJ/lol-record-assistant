# Seraphine · LOL 战绩助手

基于 [Seraphine](https://github.com/Zzaphkiel/Seraphine) 的 Windows 英雄联盟战绩查询与选人参考工具，面向国服玩家。

**LOL查战绩 · 英雄排行 · Counter 克制参考 · 海克斯大乱斗 · 个人战绩统计**

[![Release](https://img.shields.io/github/v/release/OldFarmCoder-JJ/lol-record-assistant?label=Windows%20%E4%B8%8B%E8%BD%BD)](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4)](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest)
[![License](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)

**[下载 Windows 完整包](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest/download/Seraphine.zip)** · [更新记录](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases) · [反馈问题](https://github.com/OldFarmCoder-JJ/lol-record-assistant/issues)

## 下载与使用

1. 下载 **[Seraphine.zip](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest/download/Seraphine.zip)**，解压整个文件夹，保留其中的 `_internal`。Windows 完整包无需安装 Python。
2. 运行 **`Seraphine.exe`**。在「对局大厅」点击「打开 WeGame」，再从 WeGame 启动英雄联盟。也可以从「游戏目录」直接启动客户端。
3. 连接成功后，输入召唤师名称查战绩。点击「我的战绩」查看最近对局、英雄统计和 BP 推荐复盘，或点击「英雄排行与攻略」选择分路和英雄。

首次加载游戏资源需要联网。个人配置、收藏和缓存保存在 `%APPDATA%\Seraphine`。

## 对局大厅

助手会从桌面、开始菜单和注册表查找 WeGame。没找到时，保持助手运行，手动打开一次 WeGame，助手读取到进程路径后会自动记住。登录英雄联盟后，助手会优先使用当前客户端的有效游戏目录，同时保留其他目录。

**v1.8.2** 可从大厅直接打开「我的战绩」。战术中心按英雄联盟客户端所在屏幕的可用区域定位，支持副屏在主屏左侧或上方、各屏缩放比例不同的布局。滚轮动画读取当前屏幕的刷新率，读取不到时按 60 Hz 处理。大厅、页面切换和战术中心的滚轮动画会跟随 Windows 动画设置。

默认进入对局时收起战术中心。主窗口最小化或隐藏时，助手会等你打开主窗口后再加载对局详情。开启保留对局信息的用户仍会在开局加载。焦点记录会跳过已消失的窗口和无效进程号，对局期间遇到致命错误会记录日志并退出，不弹出崩溃对话框。

首次打开海克斯大乱斗排行时，表格不再为每个数值创建独立窗口。切换榜单命中本地缓存时，先显示对应排行，再更新数据。快速反向滚动会立即取消上一次的惯性，触控板按实际滑动距离滚动。

<img src="docs/images/lobby.png" alt="对局大厅示例，连接后可进入我的生涯、我的战绩和英雄排行与攻略" width="940">

## 看图了解功能

### BP大师：后选时参考双方阵容

峡谷选人时打开「战术中心」，BP大师会随双方锁定刷新。每个候选显示头像、分路胜率和推荐理由。最多列出 12 个候选，在面板内滚动即可查看。客户端未分配位置时使用手选分路。

**五个位置默认动态推荐。** 鼠标悬停在候选上可以看排序分和各项贡献。排序分只用来比较当前阵容的候选，不能当作获胜概率。列表仍显示统计源的原始胜率。禁用、已锁和客户端明确不可选的英雄会被过滤。

**分路和对位。** 分路胜率和对位胜率按样本量连续调整权重，场次未知时保守使用。对位分比较实际胜率与双方分路基础强度推算的预期，少于 200 场时额外显示小样本提示。缺失时参考同路克制榜。对位胜率代表两个英雄同路时的整局胜率。助手根据客户端分路、惩戒和当前补丁的分路分布识别对手，推测对位会降低权重，手动指定优先。三服共强模式下分路和对位取国服数据。

**阵容和个人经验。** DraftGap 近 30 天搭配与对抗数据可跨补丁。扣除双方基础强度后，按场次收缩，并排除已经用过直接对位数据或克制榜的同一对手。其他位置仍保留补前排、应对突进等本地规则。个人分只参考当前账号已读取的最近 20 场有效排位及收藏，同路使用权重更高。同路已知结果至少 3 场才参考胜负，个人分的绝对值不超过 1.6。没有记录时按公共数据推荐。普通英雄排行不受影响。

**打野位**保留 [DraftGap 的基础强度、对位与搭配分项](https://github.com/vigovlugt/draftgap/blob/main/packages/core/src/draft/analysis.ts)。动态排序的分路项取国服、韩服、DraftGap 当前补丁分路分的 40%、40%、20%，再加阵容分和个人分。也可切换「按双服估算」或「按原版估算」查看原先的排序。双服阵容估算要求腾讯 101、OP.GG 与 DraftGap 当前补丁一致，英雄同时出现在两服打野榜，近 30 天样本折算每周至少 1000 场。缺少其他位置的分路数据时沿用原版基础强度。双服数据未就绪时，动态模式可暂用所选地区的打野榜，面板会注明。

**数据更新。** 读取到新版排行榜时会检查 DraftGap 补丁号，旧补丁的本地文件即使还在缓存期内也不能当作新版使用。其他位置不必等待搭配文件即可显示初步推荐。数据源可能比游戏更新晚，实际使用版本以界面为准。英雄技能标签、权重公式和阈值由程序维护。

### BP 推荐复盘

在「战术中心 → 我的战绩 → BP 推荐复盘」查看本机当前账号的记录。助手保留选人窗口显示过的最后一份候选顺序，并按对局 ID 与个人战绩匹配，列出锁定英雄、最终出场英雄、命中名次和胜负。点一行可以回看当时的候选；赛后结果延迟时可以「补查待结算对局」。

统计分别展示推荐内、其中前三和榜外的胜负与有效样本数。命中表示最终出场英雄在当时的名单中。也可以逐局标记「参考了 / 未参考」，单独比较本人确认过的两组。重开、未匹配和缺少候选的对局不计胜率。从本版本启用后积累，本地记录存于 `%APPDATA%/Seraphine/bp-review`，按账号隔离。

### 峡谷排行：看强度，也看选谁打他

按分路查看英雄排行、胜率、登场率与禁用率，支持国服、全球和韩服数据。右侧「选谁打他」用紧凑头像展示克制参考，**点击头像直接打开该英雄攻略**，也支持 Tab 聚焦后按回车或空格打开。

选人时，对面已锁定且出现在当前分路榜中的英雄会自动置顶、加红框，并保留原始名次，减少手动翻榜。该标记不代表已确认对方分路；表中的胜率仍是英雄整体胜率。

克制头像上的**红色虚线环**表示已禁用，**灰色虚线环**表示已选或暂不可选；悬停查看具体状态。客户端没有提供可选信息时保留“未确认”，不会把缺失数据当作未拥有。仍可打开这些英雄的攻略作参考。

<img src="docs/images/ranking.png" alt="峡谷打野排行：英雄头像、胜率、独立收藏星标与选谁打他克制参考" width="680">

### 海克斯大乱斗：在备战席里挑英雄

读取选人阶段的备选席与自己的当前英雄，在排行榜中按胜率置顶，并为前三名加上金框。选英雄时可以直接比较当前能拿到的选择，也可以查看英雄攻略与海克斯数据。

下图用模拟备战席演示按胜率置顶与前三金框，排行数值来自公开数据接口。

<img src="docs/images/mayhem.png" alt="海克斯大乱斗排行：英雄强度、胜率、登场率与近期使用记录" width="680">

### 最近对局：20／50／100场，按队列回顾

切换最近 **20／50／100场**，查看英雄、胜负、**K/D/A、对局时长**、分路、队列与时间。可分别筛选全部排位、单／双排、灵活组排或海斗；记录不足时尝试补读，并按实际场次展示。

重开单独标注。接口没有提供的KDA和时长显示“—”，旧缓存刷新后可补齐近期记录。

<img src="docs/images/recent-matches.png" alt="最近50场排位：胜负概览、逐场KDA、对局时长、分路、队列与时间" width="680">

### 英雄使用统计：最近玩了谁，打得怎么样

按使用场次整理近期英雄，显示胜负、**场均K/D/A**与最近使用时间，支持队列和分路筛选。玩过1场也会显示，方便回顾自己的英雄选择。

统计仅覆盖当前账号已读取的记录；重开和待确认结果单独统计，因此胜负之和可能小于总场次。场均KDA仅使用有完整数据的非重开对局，悬停可查看样本场次。

<img src="docs/images/champion-stats.png" alt="英雄使用统计：使用过的英雄、场次、胜负、场均KDA与最近使用时间" width="680">

### 收藏、跟随与主题

- **收藏不挡头像**：星标位于独立一列，也支持右键收藏；收藏随当前账号分别保存。
- **自动跟随模式与分路**：选人时跟随海斗／峡谷及客户端明确分配给本人的分路；手动改选后本局暂停跟随，方便自由看榜。
- **返回排行保留位置**：回到已加载的排行时复用列表与滚动位置；网络失败时可保留同筛选条件的缓存，并显示时间和重试提示。
- **浅色与深色主题**：按自己的习惯选择外观。

<details>
<summary>展开查看深色界面</summary>

<img src="docs/images/ranking-dark.png" alt="深色主题下的峡谷英雄排行与克制头像" width="680">

</details>

截图用于展示界面：排行来自公开接口，选人状态和个人战绩使用模拟演示数据。统计时间、版本和胜率以程序实际标注为准。详细操作与统计范围见 [战绩与选人操作说明](docs/战绩复盘与克制头像.md)。

## 常见问题

**怎么更新、怎么发给朋友？**

分享 [GitHub 最新版](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest)。程序内可在「设置 → 更新」点击「立即检查」。助手优先检查 [Gitee 发行版](https://gitee.com/jiagyuanxun/lol-record-assistant/releases)，连接失败时尝试 GitHub。两站版本可能不同，如未提示更新，请从 GitHub 下载完整包，退出旧版后解压到新目录。原版 Seraphine 用户首次迁移也请手动下载。

**下载页面里该选哪个文件？**

首次使用选 `Seraphine.zip`，解压即可运行；`Seraphine.7z` 供程序内更新使用；`SHA256SUMS.txt` 提供安装包校验值。GitHub 自动生成的 `Source code` 是源码，不是 Windows 完整包。

**可以识别游戏内三个候选海克斯并推荐刷新吗？**

当前支持选人阶段的备选英雄高亮与海克斯攻略数据，尚未实现游戏画面中三个候选海克斯的自动识别和刷新建议。

**选择100场，为什么显示的数量更少？**

客户端可返回的历史范围有限，而且排位、海斗等队列混在近期记录里。程序按所选队列筛选、去重并尝试补读，仍不足时展示实际已读取的数量；缓存不是完整生涯记录。

**客户端、战绩或排行加载不出来？**

先确认客户端已登录，再检查网络并点击对应页面的刷新。战绩取自客户端接口；国服排行与海斗数据来自腾讯101，全球／韩服排行来自 OP.GG。接口可用性、历史记录范围和数据更新时间会影响展示结果。

仍有问题可到 [Issues](https://github.com/OldFarmCoder-JJ/lol-record-assistant/issues) 提交程序版本、复现步骤及截图，注意遮住账号等个人信息。

## 从源码运行

需要 Windows、Python 3.11 和英雄联盟客户端。

```powershell
git clone https://github.com/OldFarmCoder-JJ/lol-record-assistant.git
cd lol-record-assistant
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r Seraphine/requirements.txt
.\.venv\Scripts\python.exe Seraphine/main.py
```

环境安装完成后，也可双击根目录的「启动源码版.cmd」。日常源码修改重启即可，无需重新打包。

## 开发与验证

- [回归测试](tests/) 覆盖启动、选人跟随、排行、复盘和更新。请在仓库根目录执行。
- [排行性能检查](tools/benchmark_rankings.py) 使用模拟数据测量页面切换和控件数量。
- [打包与更新说明](docs/发布与更新.md) 介绍完整包、校验文件和版本回退。

```powershell
.\.venv\Scripts\python.exe tests\verify_startup.py
.\.venv\Scripts\python.exe tests\verify_startup.py --silent
.\.venv\Scripts\python.exe tests\verify_desktop_redesign.py
.\.venv\Scripts\python.exe tests\verify_release_update.py
```

旧版 ARAM Home 增益服务可通过 `SERAPHINE_ARAM_APP_SECRET` 环境变量配置。未配置不影响腾讯排行与海克斯攻略。

## 来源与许可

感谢 [Zzaphkiel/Seraphine](https://github.com/Zzaphkiel/Seraphine) 原项目。本仓库是在其基础上持续改进的独立维护版本，重点优化国服排行、选人参考、海斗体验和个人战绩统计。

保留原作者声明，源码与修改部分按 [GPL-3.0](LICENSE) 提供。游戏名称、美术素材及第三方数据归各自权利人所有。
