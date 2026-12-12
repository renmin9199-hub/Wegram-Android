# Wegram 发布校验

`release-manifest.json` 是 APK、GitHub Release、官网和更新入口的共同数据源。源码版本的输入是 `gradle.properties`，提交前由工具从它推导 Android 构建号并写入源码清单及当前变更记录。README 链接公开下载和 GitHub Releases，避免重复维护发布号。发布清单在最终签名后生成，保存在源码树外。源码清单排除自身，不包含 commit 或 APK 的自引用。

## 1. 锁定源码并构建

在整理后的工作树上创建包含 `zh` 和 `en` 两条真实更新说明的 JSON 文件，并在提交前运行：

```powershell
python -B Tools/release/generate_release.py source --repo . --notes 'C:\private\release-notes.json'
```

检查变更并在本地锁定提交。当前工作区使用现有构建脚本，按提交中的源码记录读取版本号。`-ReleaseChannel public-beta` 只准备候选包和 GitHub 说明。省略该参数时为内部测试渠道。

```powershell
$manifest = Get-Content -Raw -LiteralPath (Join-Path $repo 'WEGRAM_SOURCE_MANIFEST.json') | ConvertFrom-Json
& $build -SourceRoot $repo -Commit $commit -VersionCode $manifest.versionCode -ReleaseChannel public-beta
```

构建从受控签名环境读取工具链，记录源码前后快照、完整 Gradle 参数、日志校验值和最终 APK。源码清单过时或存在未纳入的文件时停止。实际 APK 字节和签名是最终发布属性的核验依据。旧构建的证据仅用于历史审计。标准候选、诊断包与开发者包使用不同文件名，后两者只允许测试渠道。

现有 73849 是整改前锁定并构建的内部候选，缺少新流程生成的构建前完整快照。保留原包与历史证据，后续公开候选须使用新的递增构建号，重新锁定源码并完成一轮构建和验收。

## 2. 发布前门禁

先在候选源码运行转发业务回归，使用 JDK 21 和 Python 3。

```powershell
python -B Tools/tests/run_forwarding_regressions.py --jdk $env:JAVA_HOME
```

回归套件核对原生发送入口、进程恢复和去重的调用契约、回执状态、目标组持久化与旧失败记录清理。使用候选 APK 在测试账号和受控接收端覆盖断网重连、发送中终止进程、重启恢复和服务端响应超时。按目标会话核对实际送达和重复条数，并记录候选版本、提交、设备及结果。主机回归用于检查代码契约，实际送达由设备验收记录确认。

获得正式发布授权后，先将 GitHub `main` 快进到构建所用的锁定提交。若分支保护要求合并后生成新提交，则以合并提交重新锁定并构建。禁止强推和移动旧标签。此前公开包仍可通过各自标签核对。

在已锁定的源码工作树执行下列一键命令。`$bundle` 指向构建生成的候选目录。默认从 `PATH` 查找 Python 和 Git，从 `ANDROID_HOME` 查找 Build Tools 36.0.0。需要指定时，附加 `-Python`、`-Git`、`-BuildTools`、`-Java` 和 `-SourceRoot`。

```powershell
& ./Tools/release/Invoke-WegramReleaseGate.ps1 -Stage preflight -Bundle $bundle
```

门禁会复跑转发业务回归并核对 GitHub `main`、源码清单和构建提交。取得 `PASS` 和设备验收记录后，从同一提交创建发行标签，上传附件并核对草稿中的文件大小和摘要。更新说明继续从源码清单生成。历史附件及标签保持原样。

## 3. 公开回读与官网输出

经人工批准并上传 GitHub 后，用相同候选目录校验实际公开附件，并再次核对 `main`、发行标签与源码清单。随后把 GitHub 观测到的发布时间写入一个新的清单文件。用已填发布时间的清单再跑一次 `public-github`，为官网绑定最终文件的校验结果。

```powershell
& ./Tools/release/Invoke-WegramReleaseGate.ps1 -Stage public-github -Bundle $bundle
if ($LASTEXITCODE) { throw 'Public GitHub verification failed.' }
python -B Tools/release/generate_release.py record-publication `
  --manifest (Join-Path $bundle 'release-manifest.json') `
  --receipt (Join-Path $bundle 'public-github-verification.json') `
  --out (Join-Path $published 'release-manifest.json')
if ($LASTEXITCODE) { throw 'Publication metadata could not be recorded.' }
& ./Tools/release/Invoke-WegramReleaseGate.ps1 -Stage public-github -Bundle $published
```

官网使用最终的 `release-manifest.json` 和同字节摘要的 `public-github-verification.json`。中文、英文从清单读取同一 APK 名、大小、SHA-256、签名和固定源码地址，各自显示清单中的更新说明。生产环境部署须另经人工批准。任何 GitHub 回读失败都停止官网更新与推广。

官网构建从同一份已验收清单生成 `updates/android.json`。待部署目录应包含该文件和仅对该路由生效的 `Cache-Control: no-store` 规则。清单记录正式 GitHub APK 的固定下载地址、版本、包名、架构、文件大小、SHA-256 和签名证书指纹。官网 Beta 在 WE 设置中的「检查更新」读取 `https://wegram.cc/updates/android.json`，用户确认下载后由 Android 安装程序完成覆盖升级。Google Play 使用自己的更新机制。

生产部署完成后执行 `-Stage public-all`，核对 GitHub、`wegram.cc`、`wegram.tech` 双语入口、应用内更新清单及已登记的匿名镜像。更新清单返回旧版本、跳转到其他地址、允许缓存或与公开 GitHub APK 不一致时，公开验收失败。私有 R2 测试链接和开发者更新配置不纳入生产入口。

## 4. CI 门禁

`.github/workflows/release-verification.yml` 运行离线回归测试。手动校验使用标签为 `wegram-release-verification` 的专用可信 self-hosted runner，仅从主分支进入 `wegram-release-review` 人工审查环境。项目维护者需将该环境限制到主分支，配置必需审批，并为该 runner 提供 `WEGRAM_RELEASE_BUNDLE_ROOT`、`WEGRAM_RELEASE_SOURCE_ROOT` 和 Android/Java 相关环境变量。私有证据目录按构建号命名，由操作人员在受控设备上准备。流水线只有仓库读权限，不接收签名私钥、不打包工作区，也不上传 APK 或发布版本。审批、发布权限和必检状态的仓库级配置需由维护者启用。
