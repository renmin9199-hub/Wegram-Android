# Changelog

<!-- wegram-release:74429 -->
## 13.4.6 (74429)

### English

- Turn on mass spam detection in Private Chat Protection to compare repeated messages and shared promotion targets across participating accounts on this device. Four different strangers within 24 hours can trigger a review of earlier matches. Each account applies its own safeguards and action settings.
- Choose a list background for each account and theme on this device. Chats, Contacts, News, Settings and Profile share it. Your conversation wallpaper stays unchanged.
- Improve background notifications on the website build with Firebase Cloud Messaging and retain Telegram’s native fallback. Fix notification cleanup and account switching.
- Fix scrolling after opening an empty Unreplied tab. Connected voice and video calls clear earlier requests. Unanswered callbacks stay pending.
- Improve forwarding receipts for failed albums and recovery after restart. Reduce resources held after viewing photos, videos and animated emoji.

### 中文

- 私聊防骚扰新增可选的「群发广告识别」。本机已开启的账号可联合识别重复内容和相同推广目标。24 小时内有 4 个不同陌生人命中时，会回查此前的相关消息，各账号分别按自己的保护规则和处理方式执行。
- 可按当前账号和主题单独设置本机列表背景，聊天列表、联系人、新闻、设置和个人资料共用，聊天壁纸保持不变。
- 官网版接入 Firebase 云消息推送，保留 Telegram 原生推送兜底。改进切换账号后的通知清理和后台收件。
- 修复进入空「待回复」后列表可能无法滚动的问题。语音或视频通话接通后可移除此前的待回复记录，回拨未接仍保留。
- 改进相册发送失败后的转发回执与重启恢复，减少浏览图片、视频和动态表情后的资源占用。

<!-- wegram-release:74419 -->
## 13.4.6 (74419)

### English

- Add four signature themes and group day themes before night themes. Keep your current selection.
- Dismiss quick reply suggestions while typing and access forwarding groups from full-screen photos. Improve keyword matching and message menu customization.
- Include missed calls in Unreplied once the chat is read. Keep contact tabs steady and use Telegram folders for groups and channels.
- Improve account isolation, news recovery on reconnect and the readability of settings.

### 中文

- 新增御龙少年、雾屿云鲸、梵梦星澜和漠浪晨砂，日间主题排在夜间主题之前，保留当前选择。
- 改进快捷回复候选关闭、关键词匹配和消息菜单自定义。全屏看图时可使用转发分组。
- 私聊已读后，未接语音和视频来电计入待回复。优化联系人分类切换，群组和频道沿用 Telegram 原生文件夹。
- 改进多账号数据隔离、新闻重连恢复和设置页可读性。

<!-- wegram-release:74409 -->
## 13.4.6 (74409)

### English

- Use Telegram folders for groups and channels. Keep contact category tabs steady on long press.
- Match WE Settings text sizes to native settings and use the Misty Celadon accent for Feature Guide links.
- Show missed voice and video calls in Unreplied once the chat is read. Show cached posts or a confirmed empty state while your profile refreshes.

### 中文

- 群组与频道沿用 Telegram 原生文件夹。修复长按联系人分类时的闪动。
- WE 设置字号与原生设置对齐，烟雨青瓷功能指南链接使用主题强调色。
- 未接语音和视频通话在私聊已读后进入待回复。个人资料页刷新时保留缓存贴文，已确认无贴文时直接显示空态。

<!-- wegram-release:74399 -->
## 13.4.6 (74399)

### English

- Restore local group and channel folders from WE Settings, keep their pins separate and improve bulk actions in Pending Replies.
- Search within contact categories and channel notes. Use forwarding groups from photos and news, dismiss quick replies and customize message actions.
- Recover news feeds and pending settings after a connection loss. Prevent delayed requests and callbacks from affecting a replacement login.
- Keep saved story privacy and translation preferences on upgrade. Mini apps now access local storage in the background and may request biometric authorization again.

### 中文

- 可在 WE 设置中找回群组与频道文件夹，分别管理置顶，改进待回复多选操作。
- 优化分类内联系人搜索和频道备注高亮，支持看图与新闻分享时使用转发分组，完善快捷回复和消息操作菜单。
- 修复断网重连后新闻加载和设置保存问题，防止换号后旧请求及回调影响新登录。
- 升级时保留动态隐私及翻译偏好。小程序存储改为后台读写，部分小程序可能需要重新授权生物识别。

<!-- wegram-release:74389 -->
## 13.4.6 (74389)

### English

- Choose from six signature themes, the Chinese Red app icon and four new welcome screens. New installs start in English. Upgrades keep your language.
- Open WE Settings below Add Account. Search the offline Feature Guide or manage news keywords in fewer steps.
- Move contact folders, channel notes, forwarding groups, quick replies and keywords between devices from WE Settings → Cross-device sync. Snapshots in Saved Messages have no extra encryption. Anyone signed in to your account can read or forward them.
- Improve unread counts and Pending Replies after switching devices. Keep browser data, drafts and translation results separate when switching accounts.
- Protect completed downloads during cache cleanup and remove temporary files when a snapshot restore is cancelled.
- Fix update checks and add periodic background checks on supported devices.
- This website build opens shared locations in an external maps app after confirmation. In-app map picking is temporarily unavailable.

### 中文

- 新增六款臻选主题、「中国红」桌面图标和四页启动引导。首次安装默认英文，覆盖升级保留原语言。
- WE 设置移至「添加账号」下方。新增可搜索的离线功能指南，简化新闻关键词关注设置入口。
- 在「WE 设置 → 跨设备同步」中，可手动迁移联系人分组、频道备注、转发目标组、快捷回复和关键词。收藏夹快照不额外加密，任何已登录此账号的人都能读取或转发。
- 改善跨设备已读计数和「待回复」状态更新，修复切换账号时网页数据、草稿和翻译结果的隔离问题。
- 修复清理缓存时误删已完成下载的问题，取消恢复快照后清理本次临时文件。
- 修复检查更新异常，支持在后台定期检查新版。
- 本次官网版可在确认后通过手机地图应用查看收到的位置，暂不支持在应用内选点。

<!-- wegram-release:74309 -->
## 13.4.6 (74309)

### English

- Added Anti-Spam Settings to the chat list menu. Rules apply to strangers and are processed locally per account.
- Telegram Business greetings, away messages and connected-business-bot replies do not count as manual replies.
- Added confirmation-based cleanup for chats with deleted accounts to the All Chats long-press menu.
- Added per-account local Groups and Channels folders where an equivalent Telegram folder is absent.
- Added per-folder Freeze Position for muted groups while preserving message updates, unread badges and native pins.
- Added an optional Unreplied folder with a per-account count of private conversations awaiting a manual reply.

### 中文

- 聊天列表右上角新增防骚扰设置。规则仅适用于陌生人，并按账号在本地处理。
- Telegram 官方欢迎消息、离线自动回复和商业机器人代发不计入人工交流。
- 长按所有聊天可独立清理已注销账户，删除前需要确认。
- 未发现同类 Telegram 文件夹时，按账号提供本地群组和频道分类。
- 支持按文件夹设置静音群的位置静止，消息、未读角标和原生置顶继续照常更新。
- 新增可按账号启用的待回复分类，角标统计尚未人工回复的私聊会话数。

<!-- wegram-release:74299 -->
## 13.4.6 (74299)

### English

- The first welcome screen now shows that users can sign in to up to 30 accounts, with up to 10 background connections.
- The welcome screens now reflect light and dark theme changes and use smaller illustrations.
- Preserved distinct list row types during release optimization to prevent rows from displaying as the wrong control.

### 中文

- 首张引导页显示最多可登录 30 个账号，并说明最多 10 个账号可保持后台连接。
- 引导页可随深浅主题切换更新，并缩小了插画资源体积。
- 发布构建保留不同列表行的类型，避免列表项被渲染成错误控件。

<!-- wegram-release:74289 -->
## 13.4.6 (74289)

### English

- Updated to Telegram Android 13.4.6 and retained its original News and media features.
- Added support for up to 30 signed-in accounts and up to 10 background connections, with a separate Sleeping Accounts page.
- Fixed push completion tracking and skipped routine push processing for sleeping accounts when appropriate.
- Improved forwarding recovery and target selection, and fixed Bot Box service rows that appeared as switches.

### 中文

- 同步 Telegram Android 13.4.6，保留原生新闻和媒体功能。
- 支持最多登录 30 个账号、开启 10 个后台连接，并新增独立的休眠账号页面。
- 修复连续推送的处理完成信号，减少普通推送唤醒休眠账号的情况。
- 改进转发恢复和目标选择，修复机器人盒子服务入口误显示为开关的问题。

<!-- wegram-release:74279 -->
## 13.4.6 (74279)

### English

- Restore the Direct edition’s native News and Contacts navigation after removing the Wegram channel video module.
- Make Sleeping Accounts cards fill the list width, place the connection switch at the trailing edge, and give Move to sleep a rounded button in Settings and the account switcher.
- Restore Bot Box service descriptions and action rows in signed builds.

### 中文

- 移除 Wegram 自研频道视频模块，恢复官网版原生新闻和联系人导航。
- 休眠账号卡片铺满列表宽度，开关靠右。设置页和账号切换器中的「移入休眠」统一使用圆角按钮。
- 修复签名包中机器人盒子的服务入口被显示成开关、服务说明缺失的问题。

<!-- wegram-release:74249 -->
## 13.4.6 (74249)

### English

- Add a Move to sleep action to account rows in the account switcher and settings, with a confirmation before disabling the account's background connection.

### 中文

- 在账号切换器和设置里的账号行新增「移入休眠」，经确认后关闭该账号的后台连接。

<!-- wegram-release:74239 -->
## 13.4.6 (74239)

### English

- Use the native list-item factory when opening Sleeping Accounts so the row type is registered before binding.

### 中文

- 调整休眠账号页面的列表行创建方式，在绑定前完成原生列表工厂注册，修复页面打开时崩溃。

<!-- wegram-release:74229 -->
## 13.4.6 (74229)

### English

- Support up to 30 signed-in accounts with a maximum of 10 opted into background connections. Add the Sleeping Accounts screen and retain in-progress sends, transfers and calls when switching accounts.

### 中文

- 支持登录最多 30 个账号，其中最多 10 个可开启后台连接。新增休眠账号页面，切号时保留正在进行的消息发送、媒体传输和通话。

<!-- wegram-release:74219 -->
## 13.4.6 (74219)

### English

- Sync Telegram Android 13.4.6, including the native chat-list rendering and blur pipeline. Preserve Wegram features and the existing release identity.

### 中文

- 同步 Telegram Android 13.4.6 及原生聊天列表绘制和模糊链路，保留 Wegram 功能与现有发行身份。

<!-- wegram-release:74179 -->
## 13.4.4 (74179)

### English

- Add a themed Bot Box backed by the signed Chelp service directory. Verify Bot IDs before native chat and Mini App navigation. Use the verified directory for the channel, group and clone shortcuts.

### 中文

- 新增由 Chelp 签名目录驱动的 Bot Box，沿用当前主题。在原生聊天及 Mini App 跳转前核对 Bot ID，并为频道、群组和客服克隆快捷入口统一读取已验签目录。

<!-- wegram-release:74169 -->
## 13.4.4 (74169)

### English

- Use verified Google services, the current FCM token and each account's registration result to decide the native background fallback. Restore ordinary behavior after registration recovers.
- Coalesce keepalive service starts and native connection updates. Reconcile again if fallback becomes necessary while the old service is intentionally stopping.
- Avoid initializing unused account slots for push token broadcasts.
- Eliminate a duplicate chat list refresh on mention count changes while preserving unread-first ordering and native rendering.

### 中文

- 按实际 Google 服务、FCM Token 和各账号的服务端注册结果启用后台连接降级，注册恢复后撤销自动降级。
- 合并重复保活启动及原生连接状态更新，修复保活停止过程中恢复需求时可能漏启动的问题。
- 避免空闲账号因推送状态广播初始化。
- 合并提及更新触发的重复聊天列表刷新，保留未读优先及原生绘制行为。

<!-- wegram-release:74159 -->
## 13.4.4 (74159)

### English

- Use verified Google services, the current FCM token and each account's registration result to decide the native background fallback. Restore ordinary behavior after registration recovers.
- Coalesce keepalive service starts and native connection updates. Avoid initializing unused account slots for push token broadcasts.
- Eliminate a duplicate chat list refresh on mention count changes while preserving unread-first ordering and native rendering.

### 中文

- 按实际 Google 服务、FCM Token 和各账号的服务端注册结果启用后台连接降级，注册恢复后撤销自动降级。
- 合并重复保活启动及原生连接状态更新，避免空闲账号因推送状态广播初始化。
- 合并提及更新触发的重复聊天列表刷新，保留未读优先及原生绘制行为。

<!-- wegram-release:74149 -->
## 13.4.4 (74149)

### English

- Keep interrupted or timed-out forwards on the native Telegram recovery path and mark unknown outcomes as pending.
Keep forwarding group selections consistent for overlapping groups and late results, preserving native topic rules and manual changes.
Save forwarding groups in the background with rollback and limits, and retire the old local forward error records.
Defer unused account slots and improve local data migration, account cleanup and developer update handling.

### 中文

- 转发中断或超时时沿用 Telegram 原生恢复路径，未确认结果保留待确认状态。
统一普通转发和分享面板的目标组处理，保留原生话题规则和手动选择。
转发目标组改为后台保存，支持失败回滚和容量限制，清理旧转发失败记录。
延迟初始化未使用的账号槽，完善本地数据迁移、账号清理和开发版更新处理。

<!-- wegram-release:74139 -->
## 13.4.4 (74139)

### English

- Keep interrupted or timed-out forwards on the native Telegram recovery path. Show uncertain outcomes as pending until confirmed.
- Save forwarding groups in the background with rollback and capacity limits. Retire old local forward error data.
- Defer unused account slots, add a non-destructive contact folder migration, and improve local data cleanup and developer update handling.

### 中文

- 转发中断或超时时沿用 Telegram 原生恢复路径，收到确认前保留待确认状态。
- 转发目标组改为后台保存，支持失败回滚和容量限制，清理旧转发失败记录。
- 延迟初始化未使用的账号槽，补充联系人分组无损迁移，完善本地数据清理和开发版更新处理。

<!-- wegram-release:74129 -->
## 13.4.4 (74129)

### English

- Removed the Wegram Liquid Glass theme and its dedicated rendering and settings. Frosted Glacier is the default light theme and replaces the former built-in selection on upgrade.
- Updated the theme picker and onboarding to show the six current themes.

### 中文

- 移除 Wegram 液态玻璃主题、专用绘制和设置。默认日间主题改为雾面冰川，升级时自动迁移旧主题选择。
- 更新主题列表及引导页，展示当前六款主题。

<!-- wegram-release:74119 -->
## 13.4.4 (74119)

### English

- Retain the retired Crystal launcher alias for upgrade recovery and enable a supported launcher before retiring it.
- Clean up scrim bitmaps, refresh dock and blur sources on theme changes, and detach stale spoiler thumbnail callbacks.

### 中文

- 恢复仅用于升级的旧水晶图标别名，安装后先保证有可用桌面入口，再停用旧别名。
- 修复聊天弹层位图清理、主题切换时的底栏和模糊采样以及旧缩略图的遮罩回调。

<!-- wegram-release:74109 -->
## 13.4.4 (74109)

### English

- Synced Telegram Android 13.4.4 (7407) and integrated the upstream News Feed alongside WE Settings, local Quick Replies, forwarding groups, and multi-account support.
- Limited live backdrop sampling in Liquid Glass to its bottom navigation dock and fixed redundant redraw requests from multiple spoiler thumbnails in one chat row.
- Aligned the News tab style with chat folders, tightened WE Settings spacing, updated the app search Open button, and cleaned up the separators in the chat overflow menu.
- Updated the Water, Luxury, Violet, and Starry Sky launcher artwork and retired the Crystal launcher icon.

### 中文

- 将 Telegram Android 源码更新至 13.4.4（7407），接入官方新闻流。沿用 WE 设置、本地快捷回复、转发目标组和多账号功能。
- 液态玻璃主题将实时背景采样集中在底部导航栏，并修复聊天行中多张遮罩缩略图重复请求绘制的问题。
- 统一新闻分栏的材质和选中样式，整理 WE 设置间距，调整应用搜索的「打开」按钮颜色，并消除聊天页右上角菜单的横带。
- 更新水色、奢华、幽紫与星空桌面图标，移除水晶桌面图标。

<!-- wegram-release:74079 -->
## 13.4.4 (74079)

### English

- Updated the Telegram Android source baseline to 13.4.4 (7407), including the upstream networking, database, media, protocol and native dependency changes.
- Kept the upstream network engine rollout and fallback. Integrated Wegram account support, local quick replies, forwarding groups, WE Settings, branding and release protections into the new baseline.
- Retained the upstream News tab, feed and media prefetch with the official server and Premium access rules.
- Internal candidate for same-signature upgrade testing.

### 中文

- 同步 Telegram Android 13.4.4（7407）官方源码中的网络、数据库、媒体、协议和原生依赖更新。
- 沿用官方网络引擎启用及回退机制，并接入 Wegram 十账号、本地快捷回复、转发分组、WE 设置、品牌及发行安全配置。
- 保留官方 News 新闻入口、推荐流、已添加频道和媒体预加载，并沿用服务端及 Premium 权限规则。
- 本地候选版，用于验证同签名覆盖升级。

<!-- wegram-release:73869 -->
## 13.2.2 (73869)

### English

- Aligned Android release APK and App Bundle identity, signing checks, and native-library packaging.
- Applied existing no-backup rules to the official distribution variants and excluded development entry points.

### 中文

- 统一 Android 正式 APK 和 App Bundle 的应用身份、签名检查和原生库打包方式。
- 正式发行变体统一采用现有的备份排除规则，并隔离开发入口。

<!-- wegram-release:73859 -->
## 13.2.2 (73859)

### English

- Refined Liquid Glass background sampling and reduced redundant capture work while preserving the established theme style.
- Continued fixes for scrolling, profile transitions, and selector rendering introduced after the previous public Beta.
- ARM64 public Beta candidate with the existing Wegram package and signing identity.

### 中文

- 优化液态玻璃的背景采样，减少重复采样，保留现有主题风格。
- 延续上一公开测试版之后对滚动、资料页过渡及选中控件绘制的修正。
- ARM64 公开测试候选包沿用现有 Wegram 包名和签名。

<!-- wegram-release:73849 -->
## 13.2.2 (73849)

### English

- Internal candidate source record. Reuses structurally unchanged Liquid Glass capture bands and retains the existing visual design.
- The previously distributed 73849 test APK belongs to its original build commit. These release-tool changes do not create a new APK.

### 中文

- 内部候选源码记录。复用结构未变化的液态玻璃背景采样带，沿用既有视觉。
- 先前分发的 73849 测试 APK 仍对应其原始构建提交。本次发布工具整改未生成新 APK。

## 13.2.2 (73759) Public Beta

Published on 2026-12-03. Unified Liquid Glass buttons across chats, Contacts, profiles, toolbars, menus and media controls. Moved composer Undo into the long-press edit menu and removed Wegram's floating Undo/Redo strip. Preserved menu order, favorites, and the established Android package and signing identity.

[Published release and original verification notes](https://github.com/renmin9199-hub/Wegram-Android/releases/tag/v13.2.2-beta.73759) · [Source used for the published APK](https://github.com/renmin9199-hub/Wegram-Android/tree/d356cb04c7b5d9e2a63e0ea0682c6e8a1c3ceb10)

## 13.2.2 (73209) Public Beta

- Route Wegram update and compatibility prompts to the website download section.
- Preserve the installed beta package identity and regular same-signer update path.
- Retain saved settings and backfill automatic download preferences for existing eligible accounts.
- Keep underlying notification data when hiding system notifications outside the selected account scope.
- Exclude the optional Google GSA verification AAR and the Google Assistant voice adapters that depend on it from Public Beta.

## 13.2.2 Public Beta candidate

- Adds Wegram branding and a Telegram API disclosure on the introductory screen.
- Includes multiple accounts, notification scope, unread sorting and chat-folder controls.
- Includes local channel notes, forwarding groups, and customizable message and text-editing menus.
- Provides account-scoped Chelp, Huwei, and Sixin entries. The Sixin entry starts its clone flow using the `clone` payload.
- Provides native sign-out and a separate, irreversible Telegram account deletion flow.
- Adds an opt-in Android Release build for the existing beta application ID and disables public-build diagnostic entry points and account-data backup.

Device coverage, restrictions and pending checks are tracked in the release notes for the candidate APK.
