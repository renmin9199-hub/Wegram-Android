# Wegram 知识产权取证与处理

## 判断问题类型

先按事实区分 GPL 分发义务、受保护素材复制、品牌混淆或冒充。使用 Wegram 源码、保留归属信息或销售合法衍生版本属于按适用许可证可行的活动。包名相似、界面采用 Telegram 原生组件或两个产品具有相同功能，单独不足以证明复制了 Wegram 的表达或冒充 Wegram。

涉及 GPL 时，先核实谁分发了哪个二进制、许可证版本和实际采用的源码提供方式。检查下载页、安装包、商店说明、发布仓库、随附通知及可用的书面要约。记录查找方式和时间。当前没有查到链接时，记作“未找到可用的对应源码”，并在适当时向分发者询问。对共同来自 Telegram 或其他依赖的实现，核对上游基线及权利主体。 [GPL 许可证](../LICENSE) · [上游清单](../UPSTREAM.md)

## 留存证据

1. 记录应用商店、代码仓库及下载的完整公开 URL。分别记录展示的发布者、包名、versionName、versionCode、版本发布时间、采集人和 UTC 采集时间。区分来源显示的时间和本地采集时间。
2. 合法获取公开可下载的安装包，保留原始 APK 或完整分包集合、原始文件名、字节大小、下载来源、文件 SHA-256 和安装包公开签名证书指纹。保留命令输出及工具版本。分包逐一计算哈希。 [现有 APK 核验流程](WEGRAM_RELEASE_GATE.md)
3. 保存公开页面截图、网页或导出件、源码链接、许可证内容及沟通记录。对可取得的对方源码记录完整 commit、标签、归档 SHA-256 及其与 APK 的对应关系。标出对应源码、必要构建脚本、版权声明或许可证实际缺失的证据。
4. 对照 [Wegram 开发记录](../COPYRIGHT.md)，固定本方早期 commit、路径和相关差异，再与对方的明确文件或片段逐项核对。保留公共上游对照。源码未取得时写明证据边界。
5. 对品牌混淆保存名字、Logo、图标、宣传素材、发布者名称和自称官方或合作的原文与页面上下文。注明出现场景、地区、时间和可验证的混淆表现。保存本方资产原始文件、首次公开证据及许可或归属材料。
6. 保留只读原件与独立工作副本，在访问受控的位置维护文件哈希、采集及交接记录。供外部提交的副本按需脱敏。签名私钥、服务端密钥、账号凭据与私人资料不得附入公开证据。

可对每一项证据记录 `case_id`、`captured_at_utc`、`collector`、`source_url`、`item_path`、`sha256`、`version_or_commit` 和 `observation`。保留原始错误报告和回应，并将推断单独标注。

## 选择处理渠道

| 问题 | 提交前核对 | 官方渠道 |
| --- | --- | --- |
| 二进制分发可能未履行 GPL | 核对许可证、确切版本、对应源码提供方式和己方权利范围。适当时先明确询问分发者并保存回应。 | 由相关版权所有人或其授权代表决定是否采取后续措施。 [开源合规说明](../THIRD_PARTY_NOTICES.md) |
| 受版权保护的代码或素材可能被未经授权复制 | 核对具体作品、拟投诉的精确 URL、权利链、现有许可证及法律允许的使用。 | [GitHub DMCA 流程](https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy) · [Google Play 知识产权政策](https://support.google.com/googleplay/android-developer/answer/9888072) |
| 品牌混淆、虚假合作或冒充 | 核对实际标识权、使用场景和混淆证据。只有已核实的注册号才可用于声明注册。GitHub 商标流程通常要求注册资料。 | [GitHub 商标政策](https://docs.github.com/en/site-policy/content-removal-policies/github-trademark-policy) · [Google Play 冒充政策](https://support.google.com/googleplay/android-developer/answer/9888374) |

准备材料时列明具体 URL、事实时间线、涉及作品或标识、相应权利凭证、对方响应及请求事项。代表他人提交时应核实代理权限。涉及声明、签名或发送的材料由权利人或其授权代表审阅并批准。平台可能转交或公开部分申诉材料，提交前核对实际披露规则。 [GitHub DMCA 流程](https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy) · [Google Play 知识产权政策](https://support.google.com/googleplay/android-developer/answer/9888072)
