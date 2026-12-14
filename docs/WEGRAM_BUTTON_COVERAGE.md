# Wegram 按钮覆盖和设计规范

## 精品主题普通内联按钮

三项颜色分别由 `chat_inlineBotButtonBackground`、`chat_inlineBotButtonText` 和 `chat_inlineBotButtonBorder` 读取。颜色表使用 Android ARGB，`D9` 和 `E6` 分别约为 85% 和 90% 不透明度。普通按钮使用静态半透明底色，文字和单色功能图标使用同一前景色，沿原生四角在按钮内侧绘制 1 dp 细描边。

| 主题 | 半透明底色 | 文字及单色图标 | 描边 |
| --- | --- | --- | --- |
| 琥珀晴蓝 | `#D9E0F2FE` | `#0369A1` | `#260369A1` |
| 书香宝阁 | `#D9F7EFE2` | `#426B4F` | `#269A673A` |
| 奶绿樱桃 | `#DDFDEFF2` | `#B8324A` | `#26B8324A` |
| 薰草玫瑰 | `#D9F5F0FF` | `#A74735` | `#268F72BF` |
| 烟雨青瓷 | `#ADB8E3D4` | `#153F3C` | `#59FFFFFF` |
| 曜金商务 | `#E6303842` | `#F2D28B` | `#40F2D28B` |

奶绿樱桃的壁纸存在局部深色区域，按钮底色使用约 87% 不透明度，以达到 4.5∶1。烟雨青瓷使用粉青釉色 `#B8E3D4`，底色不透明度约 68%，内侧白色描边不透明度约 35%。按自带柔雾山水壁纸的 RGB 下界合成，文字对比度至少为 4.90∶1。

`BotInlineKeyboard` 从协议的 `bg_primary`、`bg_success` 和 `bg_danger` 读取语义样式。`BotButton` 优先绘制有语义样式的按钮，沿用原生背景、前景和反馈。普通按钮再读取显式配置的主题键。Premium 表情沿用原生渲染，多色表情保留自身颜色，支持跟随文字的单色表情使用对应按钮的前景色。底部机器人菜单、回复键盘、发送按钮和链接预览各自沿用原有调色路径。

主题专项验收覆盖六款主题的普通、Primary、Success 和 Danger 按钮，以及混排、单色图标、Premium 表情和样式切换。普通文字以实际壁纸合成背景上的 4.5∶1 为对比度目标。宿主绘制测试、静态配色预览和 Android 登录态截图分别记录。

## 历史专项记录

专项审查起点为公开版 73759，提交 `d356cb04c7b5d9e2a63e0ea0682c6e8a1c3ceb10`。专项候选包含 73779 的滚动和头像按钮修正。73729 的截图为历史视觉参考。下面“73729 实拍基准”一栏保留历史来源，候选版本的实机证据与状态单独记录。

## 材质与状态

`WegramCrystalGlass.ButtonMaterial` 是按钮表面的公共入口。73729 的中性填充从 `#F9F9F9` 过渡至 `#ECECEC` 与 `#DEDEDE`，沿用设备级按钮透明度，默认 35%。常规轮廓内缩 1dp，描边 0.64dp，阴影末端收回按钮坐标内。悬浮按钮额外将填充不透明度向 100% 提升一半，降低后方文字的可见度。照片视频上有白色前景的按钮使用高密度深灰变体。描边、填充、裁剪共享轮廓；机器人普通按钮可以传入原生八角半径数组。

`CrystalGlassButtonBackground` 负责 View 的有状态背景和原生回退。传入滤镜或状态色时，只有按钮底材进入受限过滤图层。Canvas 控件传入强度和按下量。禁用、焦点、选中、加载、数字和图标仍由原有交互或前景控件处理。已有 `BlurredBackgroundDrawable` 继续追踪位置并为按钮提供底图。`CrystalGlassSurface` 的卡片、列表和壁纸仍使用各自绘制路径。

## 页面和实际绘制入口

| 页面 | 组件或绘制入口 | 表面归属与处理 | 截图证据 |
| --- | --- | --- | --- |
| 首页新建聊天 | `DialogsActivity` → `FragmentFloatingButton.draw` | **本地基线**。圆形悬浮按钮自己绘制较凝实的底材，保留基线的采样与系统投影设置 | 73729 实拍基准 |
| 首页导航选中 | `MainTabsLayout.drawCrystalSelectedTab`、`MainTabsActivity`、`GlassTabView.dispatchDraw` | **本地基线**。选中胶囊共用 `drawSoftPill`，底座及未读角标沿用原路径 | 73729 实拍基准 |
| 空白手机号页下一步 | `LoginActivity` → `FragmentFloatingButton.draw` | **本地基线**。圆形自绘和原有加载状态 | 73729 实拍基准 |
| 联系人空页新联系人 | `ContactsEmptyView` → `CrystalGlassButtonBackground` | **本地基线**。CTA 背景由显式适配器绘制，内容由原控件负责 | 73729 实拍基准 |
| 联系人、邀请、选人、新建群组、话题、验证及主题预览 | `FragmentFloatingButton` 所有实例 | **接入**。统一悬浮按钮材质和已登记的采样源，副按钮保留紧凑圆形有效区 | 待相应真机页 |
| 聊天文件夹、联系人分类和 ＋ | `DialogsActivity` / `ContactsActivity` → `FilterTabsView` | **接入**。容器绘制底材，选中标签在文字下绘制，＋复用栏内点击反馈。原数字角标规则保留 | 两处 73729 实拍基准 |
| 资料中的动态、归档动态、礼物和共享媒体 | `SharedMediaLayout` → `ScrollSlidingTextTabStrip`；`MediaActivity` → `GlassTabView` | **接入**。容器和选中材质分别绘制，文字、计数、图标在选中层之上 | 待相应真机页 |
| 动态合集、礼物分类、搜索分页、数据分页、其他 ViewPager 分类 | `ProfileStoriesCollectionTabs`、`ProfileGiftsContainer`、`ViewPagerFixed.TabsView` | **接入**。统一选中材质，独立容器按已有页面配置使用采样或降级 | 待相应真机页 |
| 论坛话题、资料颜色、表情和贴纸分类 | `TopicsTabsView`、`FilledTabsView`、`PagerSlidingTabStrip`、`ScrollSlidingTabStrip` | **接入**。选中胶囊供父栏统一绘制，保留贴纸、表情、头像、主题色等预览内容 | 待相应真机页 |
| 资料页操作、音乐和展开头像 | `ProfileActionsView`、`ProfileButtonsGlass`、`ProfileMusicView` | **接入／资料页变体**。操作和音乐按钮沿用有界模糊源。头像变化期间使用同一浅色表面和深色前景。顶栏独立按钮使用稳定浅色表面 | 待相应真机页 |
| 添加贴文、保存动态、礼物和钱包资料按钮 | `ProfileActivity.Button2`、`ProfileWalletCardDialog`、`ButtonWithCounterView` | **接入**。外层负责唯一表面，内层负责标签、计数和加载，半径在入口按 dp 指定 | 待相应真机页 |
| 顶栏返回、搜索、更多、确认、排序、二维码 | `ActionBar`、`SimpleActionBar`、`ActionBarMenuItem.SearchFilterView` | **接入**。独立返回和确认按钮绘制自身材质；组合菜单由顶栏负责，小按钮保留原点击反馈；展开后的菜单由弹层背景承托 | 设置工具 73729 实拍基准 |
| 聊天输入、发送/定时、编辑、录音、流式停止 | `ChatActivityEnterView.SendButton`、输入操作绘制、`SendButtonBlockedByTypingView` | **接入**。输入内部的小控件用父栏底材；独立按钮及媒体发送适用相应变体；计数按背景保持对比 | 待相应真机页 |
| 聊天下跳、提及、回应、搜索翻页、频道辅助操作 | `ChatActivitySideControlsButtonsLayout`、`ChatActivityBlurredRoundButton`、`ChatActivityChannelButtonsLayout` | **接入**。共享圆形与频道操作胶囊。已有显式主操作颜色保持语义，提醒角标由原组件绘制 | 待相应真机页 |
| 推荐文件夹、贴纸添加、邀请、加入群组通话、通用提交及进度 | `ProgressButton` 的显式按钮调用；`ButtonWithCounterView` 默认填充按钮 | **接入**。普通主操作适配公共 Drawable；文字式取消、显式语义填充及页面指定样式保留原样 | 待相应真机页 |
| 确认弹窗、底部弹层、菜单行 | `AlertDialog` 四个操作位、`BottomSheet.BottomSheetCell`、`ActionBarMenuItem` | **接入／已符合**。独立确认按钮有共享底材，普通操作行使用原有反馈并由父弹层提供背景；保留危险文字色 | 待相应真机页 |
| 内联机器人、消息旁操作、链接预览操作 | `BotButton`、`ChatMessageBotButtons`、`ChatMessageCell`、`ChatMessageLinkPreview` | **接入／语义变体**。普通按钮共用材质及原生四角，保持回调和加载。Primary、Success、Danger、推广操作保留语义色 | 待相应真机页 |
| 附件、图片视频编辑和媒体选择 | `ChatAttachAlert`、`GlassTabView`、`PhotoViewer`、`EditCoverButton`、`PhotoViewerCoverEditor`、`PhotoFilterView` | **接入／媒体变体**。独立操作和组合工具栏分别绘制，已跟踪的采样源保留，白色前景使用高对比度底材 | 待相应真机页 |

清单按共享绘制入口和页面变体分组。截图状态记录实拍证据，完整版本验收应附候选版本、设备、主题、对应页面及截图。系统权限、系统键盘、外部网页、媒体内容、取景器快门和协议指定语义控件按宿主或原控件规则绘制。

## 专项候选真机记录索引

候选的实际机型、Android、主题、Commit SHA、现场状态及截图由 `WEGRAM_GLASS_PERFORMANCE.md` 和同批实测数据记录。未取得候选证据时，对应范围为 NOT TESTED。专用消息、账号、系统权限或设备条件缺失时为 BLOCKED。历史安装、JVM 和源码检查不能覆盖该列。

| 现场范围 | 候选必验分支 |
| --- | --- |
| 聊天首页、联系人、文件夹和底栏 | 滑动、切换、长按、取消按压、分类选中态及未读角标 |
| 登录、验证码、邀请、选人、新建群组 | 空页面、允许提交、禁用、加载、回退及键盘 |
| 设置、WE 设置、用户／频道／群组资料 | 列表、深浅主题、头像折叠与展开、多账号切换 |
| 礼物、钱包、动态、共享媒体 | 空白／有内容、发送前编辑、添加贴文及分类 |
| 聊天输入区和消息操作 | 输入、撤销、语义色、定时确认前、录音权限、跳转和回应 |
| Bot、链接预览、确认弹窗和菜单 | 单列及多列、回调加载、危险操作、弹层开合和点击反馈 |
| 附件、相册、图片／视频编辑 | 明暗媒体、必要图标、按钮选中和启用状态 |
| 论坛、贴纸、表情和搜索 | 顶部／侧边分类、空结果、分页、聚焦、TalkBack 和取消触摸 |
