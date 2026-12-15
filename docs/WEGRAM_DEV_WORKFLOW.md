# Wegram Android 开发与验收流程

## 先核对公开版

以同一轮签名 Public Beta APK 和对应源码作为基线。记录 Git 提交、APK 的 `versionName`、`versionCode`、包名、SHA-256 和签名证书指纹。按实际改动选择功能回归，发行阶段继续检查最终 Manifest、ARM64 原生库、独立安装及同签名覆盖安装，并确认公开版没有开发者调试入口和「测试版更新」。正式构建、源码对应关系及发行验收沿用 [公开版构建说明](BUILD.md)。

开发版采用显式启用的 `wegramDev` 变体。它使用与当前公开版相同的 `app.wegram.android.beta` 和发行证书，开发功能由该变体的 `app.wegram.android.DEVELOPER_TOOLS` Manifest 标记开启。开发版 APK、测试更新源与构建回执留在开发交付目录。正式发行使用 `assembleAfatRelease` 和正式流程。

## 按改动选择回归

每轮先核对 Git 改动。入口默认比较 `HEAD` 和当前工作区，包含暂存、未暂存及未跟踪文件。检查已提交的分支差异时提供 `--base`。用 `--path` 单独检查某些文件，或用 `--suite` 指定已知专项。共享消息、登录和存储路径会同时选中受影响的功能。未映射的源码或测试工具改动会列入报告，按实际依赖补查。仅在同步大版本、修改共享底层或制定新基线时扩大回归范围。

```powershell
$jdk = 'C:\Android\jdk-21'
$gradleHome = 'C:\Android\gradle-cache'
python -B Tools/tests/run_wegram_regressions.py --list
python -B Tools/tests/run_wegram_regressions.py --base HEAD --plan
python -B Tools/tests/run_wegram_regressions.py --base HEAD --jdk $jdk --gradle-home $gradleHome --report ../wegram-host-report.json
```

入口使用 Python 3.11+。JDK 也可由 `JAVA_HOME` 提供。`--gradle-home` 指向已有缓存目录，可用 `--gson`、`--re2j` 指定现成 JAR。工具只使用本机依赖。报告将源码结构断言、JVM 模拟和 SQLite 回归分别标记。普通开发默认运行有关的测试组，原有专用脚本仍可单独运行。

| 改动范围 | 优先验收及证据 |
| --- | --- |
| 30 个账号、10 个后台连接、注销和槽位复用 | 主机执行连接上限、账号隔离、登录会话、FCM 注册状态和写入失败回滚。生产推送的延迟与送达率独立实测。 |
| 防骚扰、已注销账户清理和待回复 | 主机使用生产规则、查询、SQLite 状态写入和请求处理代码。夹具覆盖自动回复与人工回复、归档、单侧删除、限流、乱序、失败回滚及迟到回调。真实收发和服务端处理使用 Telegram Test DC。 |
| 未读优先、群组位置静止、新闻关注 | 主机验证生产排序、置顶、静音群、跨账号缓存裁剪与相册乱序。列表菜单、布局、切号后的显示在模拟器中留截图。原生新闻权限与后台更新使用可用的对应测试环境验证。 |
| 录屏、耗电、流畅度、通知、休眠、硬件和 ABI | 根据改动选用可验证的页大小和 ABI 环境。真实耗电、生产推送、厂商后台行为及物理硬件功能保留专项真机验证。 |

新增用例直接调用生产类、从当前源码加载实际方法或执行生产 SQL。模拟账号、普通私聊、消息、时间和网络响应都使用本地合成夹具。替身只实现外部网络、Android 系统接口或调度，业务判定由实际代码执行。用例放在 `Tools/tests`，禁止将测试账号、测试入口或消息注入代码放进公开构建源集。

## 容量与单次处理预算

- 新增或改动可增长的输入、队列、缓存、历史记录及重试逻辑时，默认明确单条大小、累计条数或字节数、处理批次及重试上限。按实际数据规模选择合理上限，并在实现中说明超过上限后的行为。
- 在数据进入界面、内存或存储时落实上限。超长输入及时给出提示并保留编辑内容。解析和批量处理按上限提前结束或分批，在后台完成涉及大量数据的工作。
- 多账号的数据按账号限额和清理。仅裁剪可丢弃的缓存、派生记录或待处理索引，保留原始消息和用户配置。升级时对旧版本已积累的数据同样落实上限。
- 对改动涉及的上限执行边界回归，覆盖恰好达到上限、超过上限、旧数据超限及多账号互不影响。涉及重试时同时验证次数或等待时长的上限。

## Android 模拟器验收

先确认具备 SDK `emulator`、合适的系统镜像和一个专用 AVD。运行 `emulator -accel-check` 并记录宿主架构及虚拟化结果。ABI 以 Android 运行时和 APK 内的原生库实测为准。16 KB 使用实际 `adb shell getconf PAGE_SIZE` 输出 `16384`，并检查页大小兼容模式已关闭。验证官网 ARM64 原生包时，使用真实 ARM64 运行环境。x86_64 模拟器配套可安装的测试包适用于界面和相应 ABI 的冒烟验证。[Android 模拟器硬件加速](https://developer.android.com/studio/run/emulator-acceleration) · [Android 16 KB 测试说明](https://developer.android.com/guide/practices/page-sizes)

已有专用 AVD 时，从本机 SDK 启动并确认 `adb devices -l`。下面示例先用 `--dry-run` 核对目标、APK、签名、ABI 和页大小；验收时移除该参数。使用空的证据输出目录，保留测试截图、崩溃日志和 `report.json`。

```powershell
$sdk = 'C:\Android\sdk'
$candidate = 'C:\WegramPrivate\candidate.apk'
python -B Tools/tests/android_emulator_smoke.py --adb "$sdk\platform-tools\adb.exe" --serial emulator-5554 --apk $candidate --package app.wegram.android.beta --build-tools "$sdk\build-tools\36.0.0" --java "$jdk\bin\java.exe" --output ../wegram-avd-preflight --dry-run
```

- 覆盖升级使用 `--upgrade-from <已安装 versionCode>` 或 `--base-apk <已签名旧包>`，明确提供预期起点。用 `--before-steps` 和 `--steps` 检查升级前后的设置和会话。脚本限定显式指定的本机模拟器，保留数据，记录失败现场。
- 预先在专用模拟器准备合成测试身份和界面。JSON 步骤可按确切文案或资源 ID 点击、断言和截图，例如 `[{"op":"tap","by":"text","value":"QA Account B"},{"op":"assert","by":"text","value":"QA Account B"}]`。只有验证了具体界面或目标账户身份才能将对应场景记为通过。
- ARM64、16 KB 专项同时启用 `--require-native-abi arm64-v8a --require-page-size 16384 --require-no-16kb-compat`，将运行证据与签名包静态检查分开记录。

### 登录后的私有双客户端验收

场景定义保存在 [acceptance_cases.json](../Tools/tests/acceptance_cases.json)。使用专用 ARM64 测试手机 A、B，分别保持登录。A 负责主要界面，B 仅参与已授权的两人私聊和未接通话测试。常规 UI 可在 4 KB 环境执行，专用 16 KB 运行结果另行记录。

在源码目录外创建私有证据根目录 `$privateQA`。用 `$apk`、`$manifest` 指定现有 74409 或后续包含六项改动的官网签名包及同目录发布清单。预检脚本只查看元数据。设备初次准备阶段会再次用发布工具检查包名、版本、签名、原生库和摘要。以下示例中 `$sdk`、`$jdk`、`$emulator` 分别是 SDK 根目录、JDK 21 根目录和已有模拟器可执行文件。每次使用新的输出目录。

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
python -B Tools/tests/wegram_ui_preflight.py --sdk $sdk --emulator $emulator --apk $apk --output "$privateQA/environment-$stamp.json"
python -B Tools/tests/wegram_ui_acceptance.py host --jdk $jdk --output "$privateQA/host-$stamp"
$inputs = @('--sdk', $sdk, '--jdk', $jdk, '--apk', $apk, '--manifest', $manifest)
python -B Tools/tests/wegram_ui_acceptance.py report @inputs --output "$privateQA/no-devices-$stamp"
```

只执行某一项的主机检查可在 `host` 后添加 `--case WG-05`。它按场景合并选取已有 JVM、SQLite 与源码检查，不会触发 Android 构建。设备缺失时 `report` 生成六项阻塞原因并返回 2。主机脚本测试另用 `run_wegram_regressions.py --suite private-ui`。这两个入口均不自动访问设备。

连接方式参见下文的 USB、无线调试和回环转发设置。用本机私有 JSON 记录两台明确指定的序列号，结构为 `{"A":"<A 的序列号>","B":"<B 的序列号>"}`，禁止提交。ADB 在本机时选择 5037，已有 SSH 回环转发时选择 15037。

```powershell
$pair = @('--clients', "$privateQA/clients.private.json", '--port', '15037')
python -B Tools/tests/wegram_ui_acceptance.py prepare @inputs @pair --output "$privateQA/prepare-$stamp"
```

仅 `prepare` 可以在两台设备验证独立性后安装或同签名升级，保留现有帐号和数据。同版本不同文件、较高版本、签名不符或无法认证的设备会阻塞。启动成功仅表示发出了应用启动命令。由用户在两台设备各自完成登录，验证码及二步验证留在设备上。已登录时继续使用，不重登。

用户确认登录并进入目标页面后，先用 `observe` 读取本次 APK 的真实 UI 层级与原始截图。在私有目录中按观察结果指定唯一的联系人分类节点，例如 `{"by":"text","value":"<实际分类名>"}`。仅 `hold` 执行一次长按并采集视频，供逐帧复核。

```powershell
python -B Tools/tests/wegram_ui_acceptance.py observe @inputs @pair --logged-in --case WG-02 --client A --output "$privateQA/contacts-$stamp"
python -B Tools/tests/wegram_ui_acceptance.py hold @inputs @pair --logged-in --case WG-02 --selector "$privateQA/folder.private.json" --output "$privateQA/hold-$stamp"
```

单帧或录像采集成功只代表取证完成。真实交互断言须与当前设备、控件和专用测试数据对应，不能凭预检、启动、主机测试或局部截图将状态改为 PASS。失败不得自动更新视觉基线。原始 UI、录屏、数据目录和账号映射仅留在受控环境，对外只提供脱敏证据。

#### WG-05 双机通话证据复核

在本机已有 Pillow 的 Python 环境中，可以离线重放本轮语音与视频的证据。该命令不会拨号、发消息或更改隐私设置。

```powershell
python -B Tools/tests/wegram_qa_pending.py "$privateQA" --output "$privateQA/pending-$stamp.json"
```

本轮采用中文 A 接收、英文 B 拨出的专用私聊。A 的 1216×2640 画面中，会话行只暴露边界。复核程序在已确认的私聊头图上取样，再将三个阶段的可见行与样本比较。需结合两端未接与取消记录、发送端已读回执、角标变化、测试回复送达共同判断。先核对 A 的全部聊天截图中该行的未读标识。若换机、改变密度、界面语言或更换头像，先重新验证定位依据。不得直接沿用旧证据判定新包。

实机打开测试私聊时使用已核对的双方用户 ID 限定当前账号和目标会话，进入后再校验顶部名称和双方共有的测试消息。聊天列表可能随新消息重新排序，不能根据之前的列表位置点击或发送。

### 已签名候选 APK 的独立 16 KB 验收

官网候选包复用现有签名文件。运行前从可信的 `release-manifest.json` 取该 APK 的 `apkSha256`。矩阵里的每个文件都有自己的摘要，Universal 在两种架构上分别执行。脚本不调用 Gradle，不重新签名，不连接 Telegram 帐号。以下命令在项目根目录执行。

| 入口 | 环境 | 镜像与范围 |
| --- | --- | --- |
| GitHub `emulator` | Linux x86_64 + KVM | 保留 API 35 隔离 Test DC。选择 4096 或 16384，后者使用 `google_apis_ps16k;x86_64`。 |
| GitHub `candidate` 或本机 `--candidate` | Linux x86_64 + KVM | 接受含 x86_64 原生库的官网签名 APK。固定 API 36、16 KB。 |
| 本机 `--candidate` | 原生 Apple Silicon macOS，支持 Hypervisor.framework | ARM64 官网包单独使用 `system-images;android-36;google_apis_ps16k;arm64-v8a`。 |

专用测试机需要 Python 3.11+、JDK 21、Android SDK 命令行工具、可用的硬件加速、空闲的模拟器端口 5554 和已接受的相应 SDK 许可。先在测试机配置 `JAVA_HOME` 和 `ANDROID_SDK_ROOT`。命令中的 `apk` 与 `digest` 分别指向候选文件和可信清单中的 64 位十六进制摘要。

```bash
export PATH="$JAVA_HOME/bin:$ANDROID_SDK_ROOT/cmdline-tools/latest/bin:$PATH"
sdkmanager --sdk_root="$ANDROID_SDK_ROOT" --install platform-tools 'build-tools;36.0.0' emulator
"$ANDROID_SDK_ROOT/emulator/emulator" -accel-check
bash Tools/tests/run_github_android_emulator.sh --candidate "$apk" \
  "$HOME/wegram-qa-$(date +%Y%m%d-%H%M%S)" arm64-v8a "$digest"
```

在 Linux x86_64 上将最后一行的 ABI 换为 `x86_64` 并传该架构的 APK 与摘要。脚本校验包名、官网证书、摘要和原生库，安装对应官方镜像并建立一次性 AVD。只在匹配的新建 AVD 中调整兼容属性及飞行模式。初始化失败时检查 `preflight/report.json`、加速检查和模拟器日志。使用不可公开的 APK 时，测试机和证据目录必须保持私有。

运行判定同时核对内核架构、主 ABI、已安装包选择的 ABI 和 `getconf PAGE_SIZE`。支持列表里有 ARM 翻译层不能替代原生 ARM。Android 16 候选在安装前读取两个全局开关，安装后和启动后检查指定包的 `pageSizeCompat`。未知或矛盾状态、未对齐库及开启兼容的包均不能通过。API 35 Test DC 记录实际系统属性，Android 16 新增的按包兼容模式记为 `NOT_APPLICABLE`。[Android 16 兼容模式](https://developer.android.com/about/versions/16/behavior-changes-all) · [AOSP 全局开关](https://source.android.com/docs/core/architecture/16kb-page-size/16kb-backcompat-option)

每次使用新的证据目录。查看 `runtime/report.json`、`candidate*.png`、失败时可取得的 `failure.png` 及 `new-crash-buffer.txt`。离线范围包括安装、冷启动、四页英文引导、进程存活和本次崩溃缓冲区差量。没有可用设备时保留 `PARTIAL`，不会生成模拟截图。未执行的登录、切号、覆盖保留数据、网络与数据库、媒体及通话标为 `UNVERIFIED`。

只有候选离线冒烟成功时，`runtime/runtime-acceptance.json` 才写入这份 APK 与实际 ABI 的记录。保留同目录证据，按[发布门禁](WEGRAM_RELEASE_GATE.md)补验其余项目。缺条件的检查不能改填通过，Test DC 的记录不能挪用于官网包。

### GitHub Actions 托管模拟器

长期入口为 [Wegram Android Emulator smoke](../.github/workflows/android-emulator-smoke.yml)，使用标准 `ubuntu-24.04` 托管 Runner 和 KVM，按需触发。在 Actions 中选择要测的源码分支。界面或页大小改动选择 `emulator`，普通源码改动选择 `source`。源码模式按基准提交选测，默认比较当前提交的第一父提交。跨多个提交验收时传入完整的基准提交 SHA。

```powershell
gh workflow run android-emulator-smoke.yml -R renmin9199-hub/Wegram-Android --ref main -f mode=emulator -f page_size=16384
gh workflow run android-emulator-smoke.yml -R renmin9199-hub/Wegram-Android --ref main -f mode=source
```

候选模式仅用于同仓库已经可以公开的单 APK Actions 制品。指定含新工作流的分支、制品数字 ID 和 APK 摘要。此模式固定使用 x86_64 的 16384 字节系统镜像，跳过构建、NDK 和 CMake。不要把内部候选、签名密钥、登录凭证或带真实会话的截图放入公开 Actions。

```bash
gh workflow run android-emulator-smoke.yml -R renmin9199-hub/Wegram-Android \
  --ref "$qa_branch" -f mode=candidate -f candidate_artifact_id="$artifact_id" \
  -f candidate_sha256="$digest"
```

默认分支按改动选中的 10 个主机检查已通过。本轮只针对工作流、账号连接及 Test DC 隔离改动验收。[默认分支源码选测](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48937820501)

已在标准 Runner 上实际启动 Android API 35 的 x86_64 4 KiB 与 16 KiB 镜像，两次均确认 KVM 可用及运行时页大小。环境探针只覆盖模拟器启动。[4 KiB 启动证据](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48928633884) · [16 KiB 启动证据](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48928870721)

独立 QA 分支提交 `79eed9a` 基于公开源码 `2bfab26371b77beb75e625c8b984eec7088dba08`。x86_64 4 KiB 冒烟已在前轮通过。本轮使用实际页大小为 16,384 字节的 Android API 35 x86_64 镜像，关闭页大小兼容模式。Wegram `13.4.6 / 74299` 隔离测试包通过安装、启动、引导页切换和 Test DC 启动标记检查，崩溃缓冲区新增 0 条记录。官网 ARM64 包的 16 KiB 应用运行单独验收。[4 KiB 应用冒烟](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48930652054) · [16 KiB 应用冒烟](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48936048332)

普通界面冒烟选 `4096`。有页大小相关改动时选 `16384`。任务先检查 `/dev/kvm`，安装所需 SDK 组件，以 `-accel on` 启动 x86_64 模拟器。验收脚本检查 APK、系统和内核的实际 ABI，记录 `getconf PAGE_SIZE`。ARM64 官网发布包仍单独验收。云端任务构建一次性测试签名的 x86_64 安装包，使用空白 AVD，执行安装、启动、离线界面步骤及崩溃日志检查。Actions 只保留三天的合成界面、日志和校验报告。APK 与临时签名仅用于该次任务。帐号会话和真实 API 配置不得传入公开工作流。[GitHub 托管 Runner](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) · [GitHub 手动工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)

Firebase Test Lab 补充 ARM64 和真机验收。使用已配置的 Spark 项目和单个测试目标，先用 `gcloud firebase test android models list` 核对 ARM 目标与系统版本。当前 Spark 每日限额为 10 次虚拟设备、5 次真机测试。额度用尽就等待恢复。Robo 用于空白安装与基础页面。真实 Test DC 帐号流程及截图留在私有环境。16 KB 结果以设备实际页大小和运行记录为准。[Firebase Test Lab 虚拟设备](https://firebase.google.com/docs/test-lab/android/avds) · [免费额度与计费](https://firebase.google.com/docs/test-lab/usage-quotas-pricing)

## Telegram Test DC 与公开包隔离

当前 `afatWegramDev` 继承公开 Beta 的包名和发行签名，且关闭了 Test Backend 入口。专用入口 `Tools/tests/build_telegram_test_dc.py` 在公开源码目录之外准备隔离副本，使用独立包名 `app.wegram.android.testdc.beta`、测试签名和系统应用数据目录。副本在原生初始化前强制选 Test DC，并拒绝复用其他 backend 的状态。关闭 Firebase、地图和备份。构建出的 APK 使用空的 Telegram 登录 API 配置，可用于云端离线安装和界面验收。

```powershell
python -B Tools/tests/build_telegram_test_dc.py --jdk $jdk --sdk $sdk --output-root 'C:\WegramPrivate\testdc-job' --build --allow-dependency-downloads
```

验证测试包和公开包时使用实际构建产物。严格隔离检查拒绝含已知测试夹具、调试标记或 Instrumentation 的公开 APK，并要求每个随包发行的 Telegram 原生库包含生产初始化检查标记 `WEGRAM_PRODUCTION_BACKEND_ONLY_V1`。旧的 JNI 声明和 DEX 调用位置单独报告。可同时传入 `--dev-apk` 检查独立测试构建的身份及 Test DC 标记。暂时只有源码时可省略 APK 参数，产物检查应记为待验证。

```powershell
python -B Tools/tests/telegram_test_dc_isolation_test.py --release-apk 'C:\WegramPrivate\Public-Beta.apk' --aapt2 "$sdk\build-tools\36.0.0\aapt2.exe" --dexdump "$sdk\build-tools\36.0.0\dexdump.exe" --strict-native
```

历史官网 74299 通过已知测试标记与 Manifest 检查。四个 DEX 中，登录页切换调用已被裁剪。资料页仍有一个回调，切换行在公开包中保持无效位置。已检查的 Manifest 和深链无公开测试入口。74299 原生初始化仍可加载有效的既有 Test DC 状态，严格结论保留 `FAIL`。

后续公开候选需在专用环境使用合成 `tgnet.dat` 状态验证初始化。覆盖空白安装、既有生产主文件、生产备份恢复、Test DC 主文件、仅 Test DC 备份以及生产主文件带 Test DC 备份。确认生产账号可覆盖升级，拒绝的账号槽位保留文件且无法恢复网络，并分别验证默认原生路径及 Rust 引擎。APK 标记检查和设备覆盖升级分别记结果。

本地可用 `python -B Tools/tests/run_wegram_regressions.py --suite account-backend-isolation --jdk $jdk` 运行真实文件夹具。安装了 WebAssembly 工具链及 Node.js 时，自动执行原生夹具。Windows 可向 `Tools/tests/wegram_account_backend_isolation_test.py` 另传 `--clang` 指向 NDK 的 `clang++.exe`。本轮在本机及 GitHub Runner 上通过 26 项 Java 元数据检查及 24 项实际 C++ 配置读写和启动校验用例，覆盖生产及 Test DC 两种模式。新签名发行候选的 APK 和覆盖升级结果单独留档。[默认分支后端隔离回归](https://github.com/renmin9199-hub/Wegram-Android/actions/runs/48938302297)

真实网络验收在私有 AVD 执行。安装后用独立的 `--provision-api` 操作读取仓库外的 JSON 文件，文件包含获准用于测试的 `apiId` 和 `apiHash`。脚本拒绝 CI 和生产安装包，核对已安装 APK 的摘要后通过标准输入写入专用应用私有数据。启动后核对运行时 Test DC 标记 `WEGRAM_TEST_DC_ONLY_V1`，再按官方文档登录两个合成测试帐号。私有配置、测试密钥、会话和 AVD 快照留在私有环境。测试报告只保留去标识后的结果。禁止恢复正式帐号备份、使用正式业务帐号或向生产环境批量发消息。云端离线冒烟和主机模拟的结果单独记录。[Telegram 官方测试账号说明](https://core.telegram.org/api/auth#test-accounts)

在专用模拟器安装该 APK 时，使用 `android_emulator_smoke.py` 的 `--package app.wegram.android.testdc.beta --allow-test-only --require-native-abi x86_64` 参数，并在私有输出目录保存证据。ARM64 构建传 `--abi arm64-v8a` 并调整验收参数。每次构建生成独立测试签名。同一轮有登录态的测试复用该轮 APK，将新构建安装到另一个干净的私有 AVD。

```powershell
$testBuild = 'C:\WegramPrivate\testdc-x86-job'
python -B Tools/tests/build_telegram_test_dc.py --build --jdk $jdk --sdk $sdk --output-root $testBuild --gradle-cache-seed $gradleCache
& "$sdk\platform-tools\adb.exe" -s $serial install -t "$testBuild\Wegram-testdc-x86_64.apk"
python -B Tools/tests/build_telegram_test_dc.py --provision-api --serial $serial --api-config 'C:\WegramPrivate\telegram-test-api.json' --jdk $jdk --sdk $sdk --output-root $testBuild
```

| 场景 | Test DC 通过条件 |
| --- | --- |
| 消息收发 | 两账号发送和接收同一轮的合成消息标识，换向后再验证一次。 |
| 防骚扰、自动删除 | 非联系人命中规则后出现已确认回执，只在收件方删除。联系人、白名单与未命中消息仍保留。 |
| 拉黑 | 在专用测试会话确认高风险选项后，确认 Test DC 返回拉黑成功，发送方和收件方的状态与预期一致。 |
| 待回复 | 新私聊消息未读时会话不在分类内，读后仍未人工回复即进入。会话已在分类内时，收到新的未读消息会暂时移出，读后重新进入。人工回复确认后移出。同步检查列表和角标。测试账号具备所需 Business 配置时，再验证自动回复不会让已读待回复的会话移出。 |
| 群组和频道 | 创建临时测试群组和频道，确认普通私聊规则不会误处理其中消息。 |

## 记录验收结果

每次报告记录源码提交、测试用例或脚本、环境和结论。涉及 APK 时附包名、版本、SHA-256、签名和证据路径。真实推送注明构建渠道和账号条件。模拟器记录 API、ABI、页大小及兼容模式。Test DC 单独记录测试包身份和真实请求结果。生产真机记录设备、网络和实测范围。

| 证据层 | 可填写的结果 |
| --- | --- |
| 源码静态、JVM 模拟或 SQLite | 报告实际通过的断言、模拟边界和未覆盖路径。 |
| Android 模拟器或 Test Lab | 报告实际安装、覆盖、界面、截图和崩溃日志。 |
| Telegram Test DC | 报告测试服务端实际完成的发送、删除、拉黑及群组/频道操作。 |
| 正式环境真机 | 报告生产推送、真实耗电、硬件功能及需真机验证的场景。 |

`PASS` 表示本层已运行并通过，`FAIL` 表示实测或可执行门禁发现问题，`PARTIAL` 表示设备、依赖、测试账号或部分证据缺失。源码选测入口的退出码为 0（通过或无相关用例）、1（测试失败）、2（依赖或范围待核对）。同时看报告中的 `status`，无匹配用例显示 `NOT_RUN`。本层结果只覆盖实际执行的场景。

## 维护功能指南

新增臻选主题时先按 [主题制作规范](WEGRAM_THEME_STANDARD.md) 使用底版和配置生成资源，核对主题注册、名称和指南条目，再运行主题与功能指南选测。

新增、修改或移除 Wegram 自研功能时，同步更新 [功能指南收录清单](WEGRAM_FEATURE_GUIDE.md)、对应指南条目的中英文说明、搜索关键词和版本可用性。沿用已有的功能 ID。功能入口、权限、账号范围或限制变动时，校对说明与当前代码一致。数据删除、授权和通知限制等必要提示继续放在操作现场。

## 同步 Telegram 官方源码

1. 从 [官方 Android 源码库](https://github.com/TelegramMessenger/Telegram-Android) 核对目标版本、官方构建号及完整提交。按 [Telegram 可复现构建说明](https://core.telegram.org/reproducible-builds) 核对正式 APK 的版本、构建号和发布渠道，并记录对应的公开标签或可验证的提交。只核实到分支源码时，将目标记录为公开源码候选，等待发行对应关系核验。
2. 从当前通过验收的 Wegram 提交创建独立的 `sync/telegram-<version>-<build>` 分支。在该分支整合从 [已记录的上游基线](../UPSTREAM.md) 到目标提交的官方差异。当前仓库从平铺的供应源码快照开始，可将官方源码取到独立工作树，按新旧官方提交生成差异，再对 Wegram 修改做三方合并。单独核对上游子模块版本及相应的已入库文件，并保留 Wegram 补丁、同步提交及冲突处理记录。
3. 将 Wegram 功能、主题覆盖和 `wegram_*` 资源集中维护，核心页面只保留接入所需的改动。Telegram 原生界面继续使用原资源键和原生语言包加载机制。核对各中文语言包的版本、官方词条、缓存回退及其他语言显示。WE 专属文案使用独立资源。
4. 在同步分支整合完成后、合入发布分支前，按上游实际改动验证官方新增功能、账号切换与通知、官方设置与 WE 设置、联系人搜索及机器人入口。主题改动需覆盖琥珀晴蓝和曜金商务的日夜回退、旧内置主题迁移及自定义壁纸继承。冰川琥珀迁移到书香宝阁，其他旧内置主题按日夜模式迁移到对应默认主题。记录实际检查结果及待验证项。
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
