# Wegram 开发与版权证据 / Development and Copyright Record

Wegram 由 Wetech Software LLC（微界科技）运营。以下记录的是 Git 中可验证的 Wegram 项目贡献和上游来源。 [官方网站](https://wegram.cc/) · [官方源码](https://github.com/renmin9199-hub/Wegram-Android) · [support@wegram.cc](mailto:support@wegram.cc)

Git author/committer records help identify how a contribution entered the project. They do not establish a contributor's legal identity, an assignment to the operator, or ownership of all code and artwork. Existing file-level copyright and license notices remain in effect.

## 范围与证据口径

- 核对基线为本地提交 `2bfab26371b77beb75e625c8b984eec7088dba08` 和同提交的 74299 公开版。不同阶段的 Telegram 基线见 [UPSTREAM.md](UPSTREAM.md)。本索引用 UTC+08:00 转录 Git 作者日期。 [Telegram 13.4.6 上游源码树](https://api.github.com/repos/TelegramMessenger/Telegram-Android/git/trees/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7?recursive=1)
- “首见”是已审查的本地 Git 对象和保留历史中最早可确认的实现。若功能已存在于无父提交的 `25c3166ceeac37a7c817ac0835b98f906e63a9da` 导入快照，实际创作或更早提交日期未知。保留侧分支中的更早实现记录，区分其与公开主线的合并或重整记录。
- 表中“基数”取自对应提交的 `gradle.properties`，用于没有独立发行回执的中间提交。发行号仅在公开 Release、已锁定的源码清单或本地签名构建证据能对应时列出。首见日期、发行日期和公开上线日期分别记录。
- 表中的项目贡献指具体实现。Telegram 原生协议、好友和聊天数据、原生发送与编辑机制、播放器、原生渲染体系及其他上游组件继续沿用原有权利和许可。共有组件上的 Wegram 修改只归因于对应差异。

下文 `J/` 为 [TMessagesProj/src/main/java/org/telegram/](TMessagesProj/src/main/java/org/telegram/)。Git 对象可用 `git show --no-patch --format="%H %aI %s" <commit>` 查看日期和标题，用 `git show <commit> -- <path>` 复核内容。侧分支对象可能需要保留的早期工作副本。

## 自研实现的证据索引

| 项目贡献 | 首见与版本证据 | 目前源码路径及与上游的界限 |
| --- | --- | --- |
| 账号扩容及后台连接管理 | 旧 10 槽位与连接偏好在 2026-11-30 导入 `25c3166ceeac37a7c817ac0835b98f906e63a9da`（13.2.2 / 73209 源码快照）。30 槽位及 10 个后台名额首见于 2026-12-09 的侧分支 `6c0dd497388765fdc9bf3bce175ba79c7f34d259`（13.4.6 / 74229 本地签名构建）。公开整合于 `5fd3e8b1b34831e54b5512e3e7f9bb5874618097`（74289，Git 作者日期 2026-12-10）。 | `J/messenger/BackgroundConnectionPolicy.java`、`J/messenger/UserConfig.java` 与 `TMessagesProj/jni/tgnet/ConnectionsManager.cpp`。Wegram 扩展槽位及连接策略，底层账号、推送与网络引擎源于上游。 |
| 账号休眠与唤醒 | 2026-12-09，`6c0dd497388765fdc9bf3bce175ba79c7f34d259`（74229 本地构建）。侧分支 `5e8c51cdde5142491f3edf577af0d1d0c6726c6b` 同日增加休眠生命周期处理（13.4.6，基数 7424）。74289 为公开整合版。 | `J/ui/SleepingAccountsActivity.java` 与 `J/messenger/BackgroundConnectionPolicy.java`。Wegram 提供休眠策略、临时唤醒和账号管理入口，登录与消息同步沿用 Telegram。 |
| 未读优先 | 已见于 2026-11-30 导入 `25c3166ceeac37a7c817ac0835b98f906e63a9da`（13.2.2 / 73209 源码快照）。 | `J/messenger/UnreadFirstSettings.java`、`J/messenger/UnreadFirstOrder.java`、`J/messenger/UnreadFirstProjection.java` 和 `J/ui/DialogsActivity.java`。Wegram 在显示列表上增加可选排序，使用上游的未读、置顶和会话数据。 |
| 联系人分组 | 2026-12-01，`28f99ed0110eb2a40d46c1b10b5d48a08689bf4e`（13.2.2，基数 7351，保留的早期历史）。公开主线可见于 2026-12-03 的 `b40993ae529ff0c6420a469a3d85970a948e652d`（73719）。 | `J/messenger/WegramContactFolders.java`、`J/ui/WegramContactFoldersActivity.java` 及上游 `J/ui/ContactsActivity.java` 的接入点。账号隔离的本地分类与 Telegram 联系人数据和原生会话文件夹分别维护。 |
| 转发目标组 | 2026-11-30 导入 `25c3166ceeac37a7c817ac0835b98f906e63a9da` 已有保存和应用目标组。独立存储、选择及管理见同日 `4c5b713dc6d8f45791880c55ee48d02b2a70d00d`（13.2.2，基数 7331）。原生界面接入随同日 `dc2c15e63ac3e7ea13c74469898c468c8a5c6cc9`（73339）公开。 | `J/ui/ForwardGroups.java`、`J/ui/ForwardGroupStore.java`、`J/ui/ForwardGroupTargets.java` 和 `J/ui/WegramForwardGroupsActivity.java`。本地目标与选择规则属于 Wegram 实现，消息转发和服务端协议采用 Telegram 的原生机制。 |
| 快捷回复 | 2026-11-30，`ce899a4a431e9d18cd354044c2f909c2964c4c27`（13.2.2，基数 7321）。73339 发行说明记录本地快捷回复。 | `J/messenger/QuickReplyStore.java`、`J/ui/WegramQuickRepliesActivity.java`、`J/ui/Components/ChatActivityEnterView.java`。这里记录的是本地快捷回复、富文本存储和输入集成，Telegram 另有原生快捷回复及业务接口。 |
| 自定义常用编辑及消息菜单 | 已见于 2026-11-30 导入 `25c3166ceeac37a7c817ac0835b98f906e63a9da`（13.2.2 / 73209 源码快照）。 | `J/messenger/InputMenuPreferences.java`、`J/ui/WegramInputEditMenuActivity.java`、`J/ui/WegramMessageMenuActivity.java`。Wegram 保存动作的排序与显隐。动作和工具栏仍包含 Telegram 与 AOSP 的既有实现，`J/ui/ActionBar/FloatingToolbar.java` 保留 Apache 2.0 源头说明。 |
| Bot Box 与签名服务目录 | Chelp 入口已见于 2026-11-30 导入 `25c3166ceeac37a7c817ac0835b98f906e63a9da`。独立目录首见 2026-12-08 侧分支 `89ab4a9819aeaaa19fd8749f88c8fe499157988f`（13.4.4 / 74179 测试构建记录），公开整合于 74289。 | `J/ui/ChelpEntry.java`、`J/ui/WegramBotBoxActivity.java`、`J/ui/WegramServiceDirectory.java`、`J/ui/WegramServiceDirectoryStore.java`。索引涵盖客户端目录、校验与缓存，不涵盖 Telegram Bot/Mini App 原生引擎及第三方 Bot 服务。 |
| 雾面主题及欢迎界面 | 2026-11-30，内置雾面主题 `420b718b923b0d527bf83c3b507ff2bc9ea633a0`（13.2.2，基数 7326），引导图及布局贡献 `b6381b0593bbb88f309382c22cd6ed50e2b36e10`（同日，基数 7329）。液态玻璃专属实现于 2026-12-06 由 `ebef410eebacf9684170ad576a14212456318158` 移除（74129）。 | `TMessagesProj/src/main/assets/frosted_glacier.attheme`、同目录 `morning_amber.attheme` 和 `spring_green.attheme`、`J/ui/ActionBar/Theme.java`、`J/ui/IntroActivity.java`、`TMessagesProj/src/main/res/drawable-nodpi/wegram_intro_art_*.png`。Wegram 增加配色、注册入口、引导内容和本地迁移，原生控件和主题引擎保留其来源。配色和引导证据不确立素材权属。 |
| 独立版本更新机制 | 开发测试更新首见 2026-12-01 `0bad031bfd212a4f111a239cca4c265e12b3ed3c`（13.2.2，基数 7355，保留的早期历史），见于 73719 源码。2026-12-06 的 `c67b9631388145c18e433a4a5a40a856bbc7c415` 为 74139 候选加固记录。面向公开 Beta 的新入口为本地工作树改动，首次提交与发布未建立。 | `J/messenger/WegramTestUpdatePackage.java`、`J/ui/WegramTestingUpdatesActivity.java` 及 `Tools/release/`。Wegram 的发行清单与校验属于客户端扩展，安装交给 Android 系统。 |
| 双发行及发布校验 | 发布一致性门禁 `3e443d3d53f034ff82ad8d0c01b3b92af213730e` 首见 2026-12-04。双发行配置首见 2026-12-10 的 `7963198d4eba647d949f2a8b4b80f0374f3f57af`（74249 本地 QA），公开源码整合于 74289。74299 官网与 GitHub 使用 Direct 构建。 | `TMessagesProj/build.gradle`、`TMessagesProj_App/build.gradle`、`TMessagesProj_App/src/playRelease/AndroidManifest.xml`、`Tools/release/`。针对 Wegram 的渠道选择、签名配置与发布核验是扩展。Play 源码存在不等于 Play 已公开发行。 |
| 其他本地界面增强 | 2026-11-30，`ce899a4a431e9d18cd354044c2f909c2964c4c27`（13.2.2，基数 7321）增加用户 ID 展示和本地显示设置。 | `J/ui/WegramProfileUserId.java`、`J/messenger/WegramDisplayPreferences.java`。索引只涵盖本地展示与偏好。 |

## 版权所有人与授权状态

| 范围 | 已能证实 | 待确认 |
| --- | --- | --- |
| Telegram 和第三方代码 | 根 [GPL v2 许可证文本](LICENSE)、既有文件头、第三方许可证和固定上游版本。 | 对每种实际发行物核对组件清单、许可证及分发条件。 |
| 上表所列 Wegram 独立代码和修改贡献 | Git 保存实现及提交记录，部分文件明确标识 GPL-2.0-or-later。既有许可继续适用。 | 具体法律权利人、公司成立前后贡献的归属、雇佣或委托关系、已签署的转让或授权范围。 |
| Wegram 品牌及视觉资产 | 官网与客户端使用记录，以及 Git 中的图标、引导图及配色资源历史。 | 名称、Logo、宣传图、字体、参考素材及其他图形的作者和许可来源、可转让权利及实际注册状态。 [品牌声明](TRADEMARKS.md) |

如需把公司成立前的作品归入公司权利链，先确认公司成立日期、初始权利人、作品和版本范围，以及已存在的雇佣、委托或许可文件。适用美国法且采取版权转让时，应由相关权利人或其获授权代理人依法签署书面转让文件。合同、身份证明和第三方授权原件由权利人私下保管。项目提交时间、公司运营身份及 APK 签名身份各有其证据用途。 [美国著作权法 §§201、204](https://www.copyright.gov/title17/92chap2.html)

## 公开发布及留档

| 证据 | 记录 |
| --- | --- |
| 74299 公开发行 | 13.4.6 (74299)，2026-12-11 15:45:15 +08:00。 [GitHub Release](https://github.com/renmin9199-hub/Wegram-Android/releases/tag/v13.4.6-beta.74299) |
| 固定源码 | Commit `2bfab26371b77beb75e625c8b984eec7088dba08`，Git tree `22be8fc3cfa850b7647866f9400553c6dc4d8ffb`。 [源码浏览](https://github.com/renmin9199-hub/Wegram-Android/tree/2bfab26371b77beb75e625c8b984eec7088dba08) · [对应源代码归档入口](https://github.com/renmin9199-hub/Wegram-Android/archive/2bfab26371b77beb75e625c8b984eec7088dba08.tar.gz) |
| APK 文件 | `Wegram-13.4.6-74299-arm64.apk`，69,890,130 字节，包名 `app.wegram.android.beta`。 |
| APK SHA-256 | `e319947adc05a3cccb3ea2e35db47262cb52d65f34e9f2bd275329a9341c5b50` |
| 公开签名证书 SHA-256 | `6f8b2ec945507213ceb07e5f1adef81c53ed7cbe430f3fb4113e823a22ff86d3` |
| 早期公开版本示例 | 73209 标签对应 `de6c1397c8a57020e1bdc06767c8906d6675fb33`，最初导入快照另见上表。73719 对应 `b40993ae529ff0c6420a469a3d85970a948e652d`，74289 对应 `5fd3e8b1b34831e54b5512e3e7f9bb5874618097`。 [历史 Releases](https://github.com/renmin9199-hub/Wegram-Android/releases) |

每次公开发行按 [发布门禁](docs/WEGRAM_RELEASE_GATE.md) 留存完整 Git refs 和历史、已发布标签与 Release、固定源码归档、APK SHA-256、公开签名证书指纹及验签结果。保留原始发布证据。归档 SHA-256 基于实际保存的归档字节计算，Git tree 或 APK 的摘要各自单列。签名私钥、服务端密钥和账号凭证存于发布材料之外。争议处理参照[取证规范](docs/IP_PROTECTION.md)。
