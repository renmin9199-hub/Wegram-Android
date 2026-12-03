# Wegram Android 开发与验收流程

## 先核对公开版

以同一轮签名 Public Beta APK 和对应源码作为基线。记录 Git 提交、APK 的 `versionName`、`versionCode`、包名、SHA-256 和签名证书指纹。检查最终 Manifest、ARM64 原生库、独立安装及同签名覆盖安装，再在设备上确认公开版没有开发者调试入口和「测试版更新」。公开版仍使用已有的液态玻璃透明度配置。正式构建、源码对应关系及发行验收沿用 [公开版构建说明](BUILD.md)。

开发版采用显式启用的 `wegramDev` 变体。它使用与当前公开版相同的 `app.wegram.android.beta` 和发行证书，开发功能由该变体的 `app.wegram.android.DEVELOPER_TOOLS` Manifest 标记开启。开发版 APK、测试更新源与构建回执留在开发交付目录。正式发行使用 `assembleAfatRelease` 和正式流程。

## 同步 Telegram 官方源码

1. 从 [官方 Android 源码库](https://github.com/TelegramMessenger/Telegram-Android) 核对目标版本、官方构建号及完整提交。按 [Telegram 可复现构建说明](https://core.telegram.org/reproducible-builds) 核对正式 APK 的版本、构建号和发布渠道，并记录对应的公开标签或可验证的提交。只核实到分支源码时，将目标记录为公开源码候选，等待发行对应关系核验。
2. 从当前通过验收的 Wegram 提交创建独立的 `sync/telegram-<version>-<build>` 分支。在该分支整合从 [已记录的上游基线](../UPSTREAM.md) 到目标提交的官方差异。当前仓库从平铺的供应源码快照开始，可将官方源码取到独立工作树，按新旧官方提交生成差异，再对 Wegram 修改做三方合并。单独核对上游子模块版本及相应的已入库文件，并保留 Wegram 补丁、同步提交及冲突处理记录。
3. 将 Wegram 功能、主题覆盖和 `wegram_*` 资源集中维护，核心页面只保留接入所需的改动。Telegram 原生界面继续使用原资源键和原生语言包加载机制。核对各中文语言包的版本、官方词条、缓存回退及其他语言显示。WE 专属文案使用独立资源。
4. 在同步分支整合完成后、合入发布分支前，验证官方新增功能、十账号切换与通知、官方设置和 WE 设置、液态玻璃与雾面冰川主题、联系人搜索及机器人入口。记录实际检查结果及待验证项。
5. 发布候选继续使用现有应用标识与发行签名，递增最终 APK 的 `versionCode`。从上一发行版覆盖安装，确认账号、通知、语言、主题及 WE 设置仍保留。更新 [上游及供应源码记录](../UPSTREAM.md) 和随包源码清单，在构建回执记录本次 Wegram 提交、树 SHA、APK 版本、SHA-256 及签名指纹。

## 在 Windows 构建开发版

从支持开发版的 `ChelpAndroid` 源码根目录运行脚本。JDK、SDK 和签名配置沿用项目工具链。`SigningProperties` 指向本机配置，包含当前客户端配置和可覆盖现有 APK 的签名配置。`TrustedApk` 指向已确认的公开版原始 APK，用于验证包名、证书和版本关系。将客户端凭证、签名文件及密码保存在本机私有目录。

```powershell
$build = @{
    JavaHome          = 'C:\Android\jdk-21'
    AndroidSdk        = 'C:\Android\sdk'
    SigningProperties = 'C:\WegramPrivate\wegram.local.properties'
    TrustedApk        = 'C:\WegramPrivate\Wegram-Public-Beta-arm64.apk'
    OutputDirectory   = 'C:\WegramPrivate\dev-builds'
}

.\Tools\Build-InstallWegram.ps1 @build -BuildOnly
```

替换示例路径后运行。脚本执行 `:TMessagesProj_App:assembleAfatWegramDev`，使用同一套 Gradle 缓存和签名关系输出 ARM64 开发 APK。APK 文件名包含版本、架构和哈希前缀。`gradle-*.log` 与 `receipt-*.json` 记录实际构建结果、APK 校验、安装和启动耗时。`-Profile` 生成 Gradle 性能报告，依赖已缓存时可使用 `-Offline`。保持 `-Workers`、`-HeapGiB`、源码位置和缓存配置一致，比较重复构建的实测结果。Windows 原生路径过长时，可按脚本约定使用 `-ShortPathToolchainRoot`，前提是 `V:`、`W:` 可用且该源码目录没有覆盖 SDK 路径的 `local.properties`。

## 连接并覆盖安装

### 无线调试接到本机 ADB

在已授权测试手机的开发者选项中开启「无线调试」。先用手机的配对地址和配对码完成配对，再用无线调试主页面的连接地址建立连接。两个端口可能不同。工作站与手机需能在同一网络上通信。

```powershell
$adb = Join-Path $build.AndroidSdk 'platform-tools\adb.exe'
$pairAddress = Read-Host '输入配对地址 IP:端口'
& $adb pair $pairAddress
$debugAddress = Read-Host '输入无线调试的连接地址 IP:端口'
& $adb connect $debugAddress
& $adb devices -l
```

从 `adb devices -l` 复制状态为 `device` 的准确序列号。`-AndroidUser` 选择安装和启动所用的系统用户，主系统通常为 `0`。Android 系统用户各自保存应用数据，同一个包的 APK 版本可能在用户之间共享。需要验证版本隔离时使用专用测试设备。

```powershell
$serial = Read-Host '输入设备序列号'
.\Tools\Build-InstallWegram.ps1 @build -Device $serial -AndroidUser 0
```

### 显式指定已连接的 ADB Server

脚本默认使用本机 `127.0.0.1:5037`。若采用 SSH 反向转发，请先在已授权的工作站运行下列命令。最后一个 `5037` 指工作站上实际识别手机的 ADB Server 端口。选择 `15037` 作为云端回环端口，并保持 SSH 窗口开启。

```powershell
$cloud = Read-Host '输入已授权的 SSH 用户@主机'
$sshPort = [int](Read-Host '输入 SSH 端口')
ssh.exe -p $sshPort -N -T -o ExitOnForwardFailure=yes -R '127.0.0.1:15037:127.0.0.1:5037' $cloud
```

在云端用同一回环端口列出设备，再将端点和实际序列号传给脚本。

```powershell
$adb = Join-Path $build.AndroidSdk 'platform-tools\adb.exe'
& $adb -H 127.0.0.1 -P 15037 devices -l
$serial = Read-Host '输入转发后的设备序列号'
.\Tools\Build-InstallWegram.ps1 @build -AdbServerHost 127.0.0.1 -AdbServerPort 15037 -Device $serial -AndroidUser 0
```

同包名、同签名且 `versionCode` 相同或更高的 APK 可用于本地 `adb install -r` 迭代。脚本比较已安装 APK 的 SHA-256。完全相同的 APK 跳过重复安装，再启动所选 Android 用户中的应用。遇到签名冲突或降级，保留设备数据并检查 APK 与已安装版本。

## 手动验收测试更新

在开发版打开「WE设置 → 测试版更新」。新安装的测试源为空，由开发者填写已批准的 HTTPS 清单地址并主动检查。也可以用「选择 APK 文件」从设备导入。通过版本、包名和签名检查后，按页面提示确认，并在 Android 安装界面完成覆盖安装。网络下载还校验清单中的 APK 大小和 SHA-256。

如需生成清单，用 `-BuildNumber` 设置更高的项目 `APP_VERSION_CODE`，用 `-UpdateApkUrl` 提供预定的 APK 下载地址。APK 的最终 `versionCode` 以构建回执和最终 Manifest 为准，必须严格高于可信基线和设备上当前安装的版本。测试完成后，后续正式覆盖包仍需满足 Android 的版本顺序。

```powershell
$nextBuild = [int](Read-Host '输入更高的项目 APP_VERSION_CODE')
$apkUrl = [uri](Read-Host '输入候选 APK 的 HTTPS 地址')
.\Tools\Build-InstallWegram.ps1 @build -BuildOnly -BuildNumber $nextBuild -UpdateApkUrl $apkUrl
```

脚本在本地输出 APK 和 `update-*.json`。按内部测试范围分别上传到受控 HTTPS 地址，确认清单中的地址实际返回本次 APK，再在设备填写清单地址。验收时先使用真实的新版本验证成功路径，再用同版本、错误 SHA-256 或不匹配签名的测试包验证拒绝路径，并确认失败后原版本仍可启动。

## 验证液态玻璃开发参数

1. 在开发版选择「液态玻璃」主题。进入「设置 → 聊天设置」，点击带「自定义透明度」副标题的「液态玻璃」，再打开「玻璃参数调试」。记录同一屏幕的初始状态和应用内模糊开关。
2. 每次只调一项。调整背景与按钮透明度，观察预览中的底栏、面板和选中按钮。调整高光，观察轮廓亮度。用同一位置比较模糊与折射的低值和高值。
3. 模糊和折射驱动液态玻璃的水光采样器。实测使用 Android 13 或更高版本、支持硬件采样且已开启应用内模糊的设备。可用资料或聊天界面确认效果，同时检查正文、媒体、原有点击和通知。其他主题及 Telegram 独立镜头预设沿用原有逻辑。
4. 退出再进入调试页并重启开发版，核对调试值是否保留。选择「重置开发者参数」，确认开发者覆盖值恢复为普通设置和默认材质，并检查普通透明度滑块的保存值。
5. 在正式候选包中检查同样页面。公开版继续显示原有透明度设置，开发者覆盖值不参与公开版绘制。把设备、版本、主题、设置状态、截图和尚未验证的场景记录到独立验收报告。
