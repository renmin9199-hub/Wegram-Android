# Wegram 功能指南收录清单

指南共收录 65 项。这里记录稳定 ID、功能名称、入口和额外的版本条件。具体用法、数据范围和权限限制由客户端随包加载。

“共用”表示指南条目对官网 Beta 与 Google Play 都可见。功能本身仍受会话权限、账号状态或服务可用性影响。

## 已核实的隐藏入口

- **聊天和文件夹**覆盖长按「所有聊天」清理已注销账户、输入框内的对应入口、文件夹只看未读、群组位置静止、单个和批量「无需回复」。[聊天列表](../TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java) · [输入框](../TMessagesProj/src/main/java/org/telegram/ui/Components/ChatActivityEnterView.java)
- **消息和分享**覆盖空输入框撤销草稿、纯文本粘贴、清除格式、隐藏转发来源、转发组回执确认和补发条件。[消息菜单](../TMessagesProj/src/main/java/org/telegram/ui/WegramMessageMenuActivity.java) · [转发组](../TMessagesProj/src/main/java/org/telegram/ui/ForwardGroups.java)
- **联系人和资料**覆盖联系人记录搜索、分类导出和同账号合并、频道备注、数字 ID，以及频道、群组编辑页和账号资料中的机器人入口。[联系人](../TMessagesProj/src/main/java/org/telegram/ui/ContactsActivity.java) · [资料](../TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java) · [编辑资料](../TMessagesProj/src/main/java/org/telegram/ui/UserInfoActivity.java)
- **防骚扰和账号**覆盖匹配后的处理方式、已有人工交流的保护、白名单、处理记录长按、底部个人资料长按切号、休眠与接收通知的区别。[防骚扰设置](../TMessagesProj/src/main/java/org/telegram/ui/WegramPrivateChatProtectionActivity.java) · [账号管理](../TMessagesProj/src/main/java/org/telegram/ui/SleepingAccountsActivity.java) · [底部导航](../TMessagesProj/src/main/java/org/telegram/ui/MainTabsActivity.java)
- **内容和服务**覆盖非 Premium 账号的 Wegram「关注」、关键词提醒、公开贴纸和表情包克隆、跨账号停止实时位置共享，以及官网签名更新与 Google Play 的权限提示。[新闻设置](../TMessagesProj/src/main/java/org/telegram/ui/NewsSettingsActivity.java) · [克隆菜单](../TMessagesProj/src/main/java/org/telegram/ui/Components/WegramPackClone.java) · [官网更新](../TMessagesProj/src/main/java/org/telegram/messenger/WegramPublicUpdateCheck.java)

## 版本与说明整理

- Telegram 官方新闻的展示受 Premium 和服务端资格约束。Wegram 的本地关注入口在无官方新闻资格时从聊天列表菜单提供。
- 官网更新条目复用正式 Beta 的更新资格检查。Google Play 的后台通知和权限提示按 Play 变体加载，后台连接和保活服务按现有非 Play 条件加载。
- 从设置页迁移了「待回复」和联系人分类的普通说明。联系人备份涉及名称和数字 ID 的提示，以及删除、安全、权限和通知限制的操作提示，仍在原页面展示。
- 「前往设置」只用于打开独立配置页。直接在 WE 设置中操作的功能在指南中保留入口说明。
- 自研频道视频、已移除的液态玻璃主题、开发者测试更新与纯内部优化已排除。
- Bot Box 只介绍客户端目录和现有入口。独立机器人的功能、权限与服务条款由相应机器人提供。

## 完整条目

### 聊天列表与文件夹

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `managed_chats` | 显示「我管理的」 / Show “Managed by me” | 设置 → WE设置 → 聊天列表 → 显示「我管理的」。 | 共用 |
| `unreplied` | 显示「待回复」 / Show “Unreplied” | 设置 → WE设置 → 聊天列表 → 显示「待回复」。 | 共用 |
| `unread_first` | 未读通知消息优先 / Prioritize unread notification messages | 设置 → WE设置 → 聊天列表 → 未读通知消息优先。 | 共用 |
| `folder_show_unread` | 只看未读 / Show Unread | 聊天 → 长按「所有聊天」或支持此功能的文件夹 → 只看未读。 | 共用 |
| `freeze_group_position` | 位置静止 / Freeze Position | 聊天列表 → 长按包含群组的文件夹 → 群组设置 → 位置静止。 | 共用 |
| `disable_next_channel` | 禁用上滑切换未读频道 / Disable swiping to the next unread channel | 设置 → WE设置 → 聊天列表 → 禁用上滑切换未读频道。 | 共用 |
| `clear_deleted_accounts` | 清理已注销账户 / Clear Deleted Accounts | 聊天列表 → 长按「所有聊天」→ 清理已注销账户。聊天输入框的长按编辑菜单也可提供同一项操作。 | 共用 |

### 消息操作

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `message_actions` | 调整消息操作菜单 / Customize message action menu | 设置 → WE设置 → 消息操作 → 调整消息操作菜单。 | 共用 |
| `input_editing` | 调整输入框编辑菜单 / Customize input editing menu | 设置 → WE设置 → 消息操作 → 调整输入框编辑菜单。 | 共用 |
| `composer_undo` | 撤销 / Undo | 在聊天里长按输入框，选择「撤销」，也可在「更多」里查找。 | 共用 |
| `plain_text_editing` | 粘贴为纯文本 / Paste as plain text | 在聊天里长按输入框或选中文字，在编辑菜单或「更多」中查找。 | 共用 |
| `keyword_quick_replies` | 设置关键词快捷回复 / Set up keyword quick replies | 设置 → WE设置 → 消息操作 → 设置关键词快捷回复。 | 共用 |
| `forward_target_groups` | 设置转发目标组 / Set up forwarding target groups | 设置 → WE设置 → 消息操作 → 设置转发目标组。受支持的转发和分享面板里也有「我的目标组」。 | 共用 |
| `forward_without_source` | 无来源转发 / Forward without source | 长按消息 → 无来源转发，也可在支持的转发选择界面选择「隐藏来源」。 | 共用 |
| `forward_receipt` | 最近一次多目标转发结果 / Latest forwarding results | 支持的转发选择面板 → 我的目标组 → 最近一次多目标转发结果。有回执时会显示此项。 | 共用 |
| `link_previews` | 显示链接预览 / Show link previews | 设置 → WE设置 → 消息操作 → 显示链接预览。 | 共用 |

### 联系人与运营管理

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `contact_folders` | 联系人分类 / Contact folders | 联系人 → 点击分类栏的「＋」，也可长按分类标签。 | 共用 |
| `contact_folder_backup` | 备份与恢复 / Backup and restore | 联系人 → 分类栏「＋」→ 联系人分类 → 备份与恢复。 | 共用 |
| `contact_history_search` | 联系人聊天记录搜索 / Search contact chat history | 联系人 → 点击搜索，输入姓名、用户名或私聊中的关键词。 | 共用 |
| `channel_note` | 设置备注 / Set local note | 打开广播频道资料 → 右上角菜单 → 设置备注。 | 共用 |
| `profile_user_id` | 显示用户数字 ID / Show numeric user ID | 设置 → WE设置 → 显示与提醒 → 显示数字用户 ID。 | 共用 |

### 安全与防骚扰

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `private_chat_protection` | 防骚扰设置 / Anti-Spam Settings | 聊天列表 → 右上角菜单 → 防骚扰设置。 | 共用 |
| `antispam_username_rules` | 用户名拦截词 / Username & Name Filters | 聊天列表 → 右上角菜单 → 防骚扰设置 → 用户名拦截词。 | 共用 |
| `antispam_message_rules` | 消息拦截词 / Message Filters | 聊天列表 → 右上角菜单 → 防骚扰设置 → 消息拦截词。 | 共用 |
| `antispam_filter_action` | 处理方式 / Filter Action | 聊天列表 → 右上角菜单 → 防骚扰设置 → 处理方式。 | 共用 |
| `antispam_manual_reply_safety` | 人工交流后的保护 / Manual Reply Protection | 聊天列表 → 右上角菜单 → 防骚扰设置。 | 共用 |
| `antispam_allowlist` | 白名单 / Allowlist | 聊天列表 → 右上角菜单 → 防骚扰设置 → 白名单；也可长按「拦截记录」中的一条记录。 | 共用 |
| `antispam_filter_history` | 拦截记录 / Filter History | 聊天列表 → 右上角菜单 → 防骚扰设置 → 拦截记录。 | 共用 |

### 多账号与通知

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `multi_account_login` | 添加账号 / Add Account | 设置 → 账号卡片 → 添加账号。也可以在「管理账号」或长按「个人资料」打开的菜单中添加。 | 共用 |
| `cross_device_sync` | 跨设备同步 / Cross-device sync | 设置 → WE 设置 → 跨设备同步。仅手动保存和恢复同一账号的收藏夹快照，文件不额外加密。 | 共用 |
| `manage_accounts` | 管理账号 / Manage Accounts | 设置 → 账号卡片 → 管理账号。也可从「账号」页进入，或长按底部「个人资料」打开菜单。 | 共用 |
| `account_switcher` | 账号切换器 / Account Switcher | 长按底部导航栏的「个人资料」。 | 共用 |
| `sleeping_accounts` | 移入休眠 / Move to sleep | 长按底部「个人资料」，点击账号旁的「移入休眠」；也可在设置 → 管理账号关闭对应开关。 | 共用 |
| `account_notification_scope` | 通知范围 / Show notifications for | 设置 → 通知 → 显示通知范围 → 所有账号。 | 至少登录两个账号 |
| `website_background_connection` | 后台连接 / Background Connection | 设置 → 通知 → 其他 → 后台连接；「管理账号」也有对应账号的开关。 | 非 Google Play |
| `play_background_notifications` | 后台通知 / Background notifications | 设置 → 通知 → 其他 → 后台通知。 | Google Play |
| `website_keep_alive_service` | 后台通知 / Keep-Alive Service | 设置 → 通知 → 其他 → 保活服务。 | 非 Google Play |
| `permanent_account_deletion` | 永久注销账号 / Permanently delete account | 设置 → 账号 → 危险操作 → 永久注销账号。 | 共用 |

### 新闻与内容

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `news_following` | 新闻关注 / News Following | 从「新闻」进入「关注」并点设置图标。账号没有新闻页时，可从聊天列表右上角菜单打开「关注」。 | 共用 |
| `news_following_notifications` | 关注消息提醒 / Notify About Matching Posts | 关注 → 设置图标 → 关注消息提醒。 | 共用 |
| `clone_stickers` | 克隆贴纸包 / Clone Sticker Pack | 在聊天中打开公开贴纸包预览 → 右上角菜单 → 克隆贴纸包。 | 共用 |
| `clone_emoji` | 克隆表情包 / Clone Emoji Pack | 在聊天中打开自定义表情包预览 → 右上角菜单 → 克隆表情包。 | 共用 |

### 个性化设置

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `theme_amber_sky` | 琥珀晴蓝 / Amber Sky | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_book_pavilion` | 书香宝阁 / Book Pavilion | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_pistachio_cherry` | 奶绿樱桃 / Pistachio Cherry | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_lavender_rose` | 薰草玫瑰 / Lavender Rose | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_misty_celadon` | 烟雨青瓷 / Misty Celadon | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_obsidian_gold` | 曜金商务 / Obsidian Gold | 设置 → 聊天设置 → 主题颜色。 | 共用 |
| `theme_dragon_rider` | 御龙少年 / Dragon Rider | 设置 → 聊天设置 → 主题颜色。 | 共用 <!-- wg-theme:dragon_rider:de1df778394e7d5c --> |
| `theme_misty_isle_whale` | 雾屿云鲸 / Misty Isle Whale | 设置 → 聊天设置 → 主题颜色。 | 共用 <!-- wg-theme:misty_isle_whale:8a7a92c37cd67f36 --> |
| `theme_starry_reverie` | 梵梦星澜 / Starry Reverie | 设置 → 聊天设置 → 主题颜色。 | 共用 <!-- wg-theme:starry_reverie:bdeeb2b5083942d6 --> |
| `theme_silver_dunes` | 漠浪晨砂 / Silver Dunes | 设置 → 聊天设置 → 主题颜色。 | 共用 <!-- wg-theme:silver_dunes:0d76fac34fc2f8b1 --> |
| `launcher_icons` | 应用图标 / App Icon | 设置 → 聊天设置 → 应用图标。 | 共用 |
| `hide_own_birthday` | 隐藏生日填写提示 / Hide birthday setup prompt | 设置 → WE设置 → 显示与提醒。 | 共用 |
| `hide_contact_birthdays` | 隐藏联系人生日提醒 / Hide contact birthday reminders | 设置 → WE设置 → 显示与提醒。 | 共用 |

### 机器人盒子与生态服务

| 功能 ID | 功能 | 使用入口 | 版本条件 |
| --- | --- | --- | --- |
| `bot_box` | 机器人盒子 / Bot Box | 设置 → WE设置 → 关于与支持 → 机器人盒子。 | 共用 |
| `chelp_channel_assistant` | Chelp 频道助手 / Chelp Channel Assistant | 进入可管理的频道 → 频道资料 → 编辑 → Chelp 频道助手。 | 共用 |
| `huwei_group_manager` | Huwei 群组管理 / Huwei Group Manager | 进入可管理的群组 → 群组资料 → 编辑 → Huwei 群组管理。 | 共用 |
| `clone_support_bot` | 克隆双向客服 / Clone Support Bot | 设置 → 账号，或个人资料 → 编辑信息 → 克隆双向客服。 | 共用 |
| `stop_all_live_locations` | 停止全部实时位置共享 / Stop all live-location sharing | 在聊天列表打开实时位置共享栏，再在共享列表选择「全部停止」。 | 共用 |
| `website_updates` | 检查更新 / Check for updates | 设置 → WE设置 → 关于与支持 → 检查更新或「发现新版本」。 | 官网 Beta |
| `about_wegram` | 关于 Wegram / About Wegram | 设置 → WE设置 → 关于与支持 → 关于 Wegram。 | 共用 |
| `support_links` | 关于与支持 / About & Support | 设置 → WE设置 → 关于与支持。 | 共用 |
| `play_contacts_consent` | 同步设备联系人 / Sync device contacts | 设置 → 隐私与安全 → 同步联系人。 | Google Play |
| `play_location_consent` | 允许访问位置 / Allow location access | 打开聊天 → 附件 → 位置。 | Google Play |
