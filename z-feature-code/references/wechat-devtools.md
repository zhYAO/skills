# 微信开发者工具实测与截图复核

在微信开发者工具内走完当前需求涉及的流程。下文的命令、按钮和场景是测试示例，不能据此给产品加功能。

## 1. 先列要走的路径

按当前需求的验收点和已确认的设计版本列用例。每条写清入口、前置数据、操作、预期结果、要截的状态和对应图号或节点。只回归本次改动直接影响的旧路径，不扩展到无关模块。

- 按业务区分角色、首次与再次进入、入口参数和历史数据。登录、扫码或分享有上下文时，从对应入口进入。直接打开结果页只能辅助定位。
- 按验收点选取相关分支，如提交、取消、返回重进、拒绝授权、校验失败、登录失效和恢复。改动涉及请求时序时，再用慢响应、连续点击或旧请求晚到验证重复提交和错页回填。
- 例如只改资料保存失败的提示，就从资料入口进入编辑，模拟保存失败，核对等待状态、提示和输入保留情况。按影响补测正常保存和回读，不重走无关的注册、下单流程。原稿没有加载提示和重试按钮时，检查它们是否意外出现。

## 2. 确认测的是本次构建

1. 查项目说明、包管理器、构建配置和 `project.config.json`。记录源码版本与本地改动、目标环境、微信开发者工具版本、基础库、机型和窗口宽度。先跑相关 lint、测试和微信构建。
2. 重新生成微信包，核对项目目录及 `miniprogramRoot` 指向的 `app.json`。框架源码改动后先等重新打包完成，再在工具内编译。检查编译面板、控制台、网络请求和首屏，特别留意 WXSS 解析、启动异常和白屏。
3. 优先用项目已有测试环境和脚本。需要模拟时用独立测试包、虚构数据和本机服务，列出哪些请求或微信回调被替换。不要改正式环境配置或把测试入口写进产品。模拟包与交付包配置不同，交付包还要单独编译并检查启动。

### 项目有 `test:weapp` 时

先在项目根目录看 `package.json` 的 `scripts.test:weapp` 及其实现。确认测试包位置、构建方式、数据重置方式、请求目的地、退出时的清理范围。缺少脚本时直接走第 3 节。不要往业务项目添加演示代码。

以下为已有交互式脚本的操作示例。使用项目实际的包管理器、开发者工具路径、依赖版本和菜单。以 npm 项目为例，确认微信开发者工具已开启服务端口后运行。

```powershell
npm pkg get scripts.test:weapp
npm run test:weapp
```

1. 如果脚本要求单独安装自动化依赖，按该脚本的首次运行提示操作。例如仅当它明确从 `.temp/weapp` 加载 `miniprogram-automator@0.12.1` 时，执行 `npm install --prefix .temp/weapp --no-save --no-package-lock --ignore-scripts miniprogram-automator@0.12.1`，再启动。脚本支持 `WECHAT_CLI` 时，可通过该环境变量指定 `cli.bat` 的实际位置。
2. 等待本机服务、独立构建和工具连接完成。保留终端进程。出现交互菜单后输入 `help`，选本需求的场景，再到模拟器从业务入口操作。检查初始数据并截图。
3. 例如要复核保存失败后的恢复，先完成输入，再输入 `error`，触发目标请求。截取失败界面，核对提示和输入状态，再次提交并验证结果。`slow` 或 `offline` 只在需要慢响应或断网时使用。确认没有其他请求提前消耗故障。`clear` 只能清除尚未触发的故障。
4. 需要保留本轮数据重新进入时用 `again`。重选初始场景可能重置数据。分别验证真实返回和重新进入，记录指令、请求、断言与截图。需真机覆盖的部分单独验证。
5. 证据保存后用 `quit` 退出，检查本次服务和测试项目已关闭。上述指令都以脚本实际支持为准，不推断脚本提供自动截图、自动验收或报告生成能力。

## 3. 在工具里操作并留证

可直接在模拟器逐步操作并截图。自动化时先看项目脚本实际做了什么。脚本若只打开项目并提供场景切换，仍需完成点击、输入、返回、断言和截图。若模拟接口也由该脚本提供，用异步方式启动测试进程，避免等待进程退出时阻塞接口。

Windows 上没有现成启动脚本时，可在开发者工具「设置 → 安全设置」确认已开启服务端口。把 `$cli` 设为本机 `cli.bat` 的完整路径，`$project` 设为包含 `project.config.json` 的测试项目目录，`$port` 选空闲的本机自动化端口。

```powershell
& $cli auto --project $project --auto-port $port
```

使用项目可用的 `miniprogram-automator`，等工具就绪后连接。下面演示从入口点进下一页并截图。把示例存为能加载该依赖的 `check.mjs`，先准备测试数据和截图目录。参数按顺序传入自动化端口、测试 AppID、带参数的入口、触发元素选择器、目标页路径（不含开头的 `/` 和查询参数）、就绪元素选择器、仓库外的 PNG 绝对路径。

```powershell
node check.mjs $port $testAppId $entry $selector $expectedPath $readySelector $imagePath
```

```js
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import automator from 'miniprogram-automator'

const [port, appId, entry, selector, expectedPath, readySelector, imagePath] = process.argv.slice(2)
assert.ok(imagePath, '请补全场景参数和截图路径')
const mp = await automator.connect({ wsEndpoint: `ws://127.0.0.1:${port}` })
try {
  const actualId = await mp.evaluate(() => wx.getAccountInfoSync().miniProgram.appId)
  assert.equal(actualId, appId, '请核对测试项目')
  const page = await mp.reLaunch(entry)
  assert.ok(page, '未进入起始页')
  await page.waitFor(selector)
  const trigger = await page.$(selector)
  assert.ok(trigger, selector)
  await trigger.tap()

  // 点击完成时，微信可能仍在等待业务请求或页面切换。
  const deadline = Date.now() + 10000
  let result = await mp.currentPage()
  while (result?.path !== expectedPath && Date.now() < deadline) {
    await wait(100)
    result = await mp.currentPage()
  }
  assert.equal(result?.path, expectedPath)
  await result.waitFor(readySelector)
  // 示例截取稳定的表单首屏。按实测过渡时间调整，短暂提示应在触发时另截。
  await wait(600)
  await mp.screenshot({ path: imagePath })
} finally {
  mp.disconnect()
}
```

- 用 `input()` 填写、`navigateBack()` 返回，核对 `pageStack()`、字段保留或清空、请求参数和次数。等待可验证的状态，超时记录停在哪一步。示例只检查一次跳转，仍要补齐业务断言，并检查控制台和 `mp.on('exception', …)` 捕获的异常。
- 用 `mockWxMethod` 替代测试环境无法调用的微信能力，或向现有授权按钮触发对应事件。分别记录模拟成功和拒绝的结果。失败时保存现场及脱敏日志。
- 长页用 `mp.pageScrollTo(纵向位置)` 分段滚动，局部滚动区用对应 `scroll-view` 的 `scrollTo(x, y)`。相邻截图留一段重叠区域，检查底部内容、固定按钮和遮挡。返回后再截取需要还原的状态。
- 完成后恢复替换的接口和回调，断开自动化连接，停止本次启动的模拟服务。只关闭自己启动的测试项目，保留用户原有会话。

## 4. 逐张看图，再给结论

1. 打开原稿和本次截图，按同一内容宽度并排核对。先看有无多余或遗漏，再看字号、行高、断行、间距、对齐、按钮热区、弹层位置、导航与安全区。区分设计像素、逻辑像素和截图倍率。例如 750 宽的稿上 188 高，在 375 逻辑宽下等比为 94。还要核对当前设备状态栏、胶囊和标题位置。
2. 列出截图无法证明的项目。原生授权框、键盘、系统手势或 Canvas 未出现在截图里时，用窗口截图、实际交互、像素读取或扫码解码补证。依赖真实账号、后端或真机的结果单列，缺证时标为待验证。
3. 逐项登记下面的记录。截图用脱敏数据，默认存到仓库外，以可打开的路径关联原图和实测图。缺稿、无法启动或仅在模拟环境验证时写明影响，结论限于实际验证的场景。

| 需求 / 场景 | 环境与数据来源 | 入口和操作 | 预期与原稿位置 | 实测与截图 | 结论与待办 |
| --- | --- | --- | --- | --- | --- |
| 示例 · 保存失败 | 微信模拟器，模拟保存失败 | 从列表进入编辑，保存后返回 | 需求指定的文案，注明获准借用的图号及区域 | 记录实际文案、行数、返回结果与截图路径 | 未执行，待实测 |

只统计当前需求的用例和截图。汇总已执行与应执行的用例数、已对照与应对照的截图数、失败项和未验证项。获准修复后重新构建，重走失败场景和直接受影响的旧路径，用新截图复核。

## 5. 生成并打开两份核对文件

按[核对产物说明](review-artifacts.md)生成 `原稿对照.html` 和 `<需求名>核对.html`，逐项检查图片和结论，再把两个本地链接放入最终回复。模拟器与真机分别记录。真机注明机型、系统、微信版本和测试数据来源。需要真机的手势或原生能力，只有模拟器截图时保留相应缺口。
