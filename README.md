# Seraphine · LOL 战绩助手

基于 [Seraphine](https://github.com/Zzaphkiel/Seraphine) 的 Windows 英雄联盟战绩查询与选人参考工具，面向国服玩家。

**LOL查战绩 · 英雄排行 · Counter 克制参考 · 海克斯大乱斗 · 个人战绩统计**

[![Release](https://img.shields.io/github/v/release/OldFarmCoder-JJ/lol-record-assistant?label=Windows%20%E4%B8%8B%E8%BD%BD)](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4)](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest)
[![License](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)

**[下载 Windows 完整包](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest/download/Seraphine.zip)** · [更新记录](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases) · [反馈问题](https://github.com/OldFarmCoder-JJ/lol-record-assistant/issues)

## 功能概览

- **BP 大师**：选人时结合双方阵容和个人记录提供候选参考。
- **排行与攻略**：查看峡谷英雄排行、对位参考和英雄攻略。
- **海克斯大乱斗**：比较备选英雄的排行，并查看英雄攻略。
- **我的战绩**：查看最近对局、英雄统计和 BP 推荐复盘。

## 下载与使用

1. 下载 **[Seraphine.zip](https://github.com/OldFarmCoder-JJ/lol-record-assistant/releases/latest/download/Seraphine.zip)**，解压整个文件夹，保留其中的 `_internal`。Windows 完整包无需安装 Python。
2. 运行 **`Seraphine.exe`**。在「对局大厅」点击「打开 WeGame」，再从 WeGame 启动英雄联盟。也可以从「游戏目录」直接启动客户端。
3. 连接成功后，输入召唤师名称查战绩。点击「我的战绩」查看最近对局、英雄统计和 BP 推荐复盘，或点击「英雄排行与攻略」选择分路和英雄。

首次加载游戏资源需要联网。个人配置、收藏和缓存保存在 `%APPDATA%\Seraphine`。

## 对局大厅

助手会从桌面、开始菜单和注册表查找 WeGame。没找到时，保持助手运行，手动打开一次 WeGame，助手读取到进程路径后会自动记住。登录英雄联盟后，助手会优先使用当前客户端的有效游戏目录，同时保留其他目录。

连接客户端后，可从大厅进入我的战绩或英雄排行与攻略。战术中心根据客户端所在屏幕定位，支持多屏和不同缩放比例；进入对局时默认收起。

主窗口最小化或隐藏时，对局详情会在重新打开窗口后加载；开启保留对局信息时仍会在开局加载。排行榜命中本地缓存时先显示缓存，再更新数据。界面动画跟随 Windows 动画设置。

<img src="docs/images/lobby.png" alt="对局大厅示例，连接后可进入我的生涯、我的战绩和英雄排行与攻略" width="940">

## 功能详解

### BP 大师：选人时的阵容参考

峡谷选人时打开「战术中心」，BP大师会随双方锁定刷新。每个候选显示头像、分路胜率和推荐理由。最多列出 12 个候选，在面板内滚动即可查看。客户端未分配位置时使用手选分路。

五个位置都会显示动态推荐，悬停候选英雄可查看评分和推荐理由。禁用、已锁定或不可选的英雄会被过滤。推荐仅供参考，数据可能随版本和来源更新；阵容参考借鉴 [DraftGap](https://github.com/vigovlugt/draftgap/blob/main/packages/core/src/draft/analysis.ts)。

### BP 推荐复盘

在「战术中心 → 我的战绩 → BP 推荐复盘」查看本机当前账号的推荐记录、最终选择和胜负；点击记录可回看候选，也可标记是否参考。记录保存在本机，重开、不匹配或缺少候选的对局不计入胜率。

<img src="docs/images/bp-review-new.png" alt="BP 推荐复盘" width="680">

### 峡谷排行：看强度，也看选谁打他

按分路查看英雄排行、胜率、登场率和禁用率，也能查看克制关系。点击头像可打开英雄攻略；选人时会标记已选或禁用的英雄。数据仅供参考，以客户端实际状态为准。

<img src="docs/images/ranking-new.png" alt="战术中心英雄排行榜" width="680">

英雄攻略示例（符文、技能加点和出装）：

<img src="docs/images/hero-guide-new.png" alt="战术中心英雄攻略" width="680">

### 海克斯大乱斗：在备战席里挑英雄

读取选人阶段的备选席与自己的当前英雄，在排行榜中按胜率置顶，并为前三名加上金框。选英雄时可以直接比较当前能拿到的选择，也可以查看英雄攻略与海克斯数据。

<img src="docs/images/mayhem-new.png" alt="海克斯大乱斗排行" width="680">

### 最近对局：20／50／100场，按队列回顾

切换最近 **20／50／100场**，查看英雄、胜负、**K/D/A、对局时长**、分路、队列与时间。可分别筛选全部排位、单／双排、灵活组排或海斗；记录不足时尝试补读，并按实际场次展示。

重开单独标注。接口没有提供的KDA和时长显示“—”，旧缓存刷新后可补齐近期记录。

<img src="docs/images/recent-matches-new.png" alt="最近对局记录" width="680">

### 英雄使用统计：最近玩了谁，打得怎么样

按使用场次整理近期英雄，显示胜负、**场均K/D/A**与最近使用时间，支持队列和分路筛选。玩过1场也会显示，方便回顾自己的英雄选择。

统计仅覆盖当前账号已读取的记录；重开和待确认结果单独统计，因此胜负之和可能小于总场次。场均KDA仅使用有完整数据的非重开对局，悬停可查看样本场次。

<img src="docs/images/champion-stats-new.png" alt="英雄使用统计：使用过的英雄、场次、胜负、场均KDA与最近使用时间" width="680">

### 收藏、跟随与主题

- **收藏不挡头像**：星标位于独立一列，也支持右键收藏；收藏随当前账号分别保存。
- **自动跟随模式与分路**：选人时跟随海斗／峡谷及客户端明确分配给本人的分路；手动改选后本局暂停跟随，方便自由看榜。
- **返回排行保留位置**：回到已加载的排行时复用列表与滚动位置；网络失败时可保留同筛选条件的缓存，并显示时间和重试提示。
- **浅色与深色主题**：按自己的习惯选择外观。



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

## 更多资料

更多项目资料见 [项目文档](docs/)。

## 来源与许可

感谢 [Zzaphkiel/Seraphine](https://github.com/Zzaphkiel/Seraphine) 原项目。本仓库是在其基础上持续改进的独立维护版本，重点优化国服排行、选人参考、海斗体验和个人战绩统计。

保留原作者声明，源码与修改部分按 [GPL-3.0](LICENSE) 提供。游戏名称、美术素材及第三方数据归各自权利人所有。
