# Changelog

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
