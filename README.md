# work-skills

> Agent Skills（`SKILL.md` 格式）集合，跨 coding agent 取用——兼容 Claude Code / Cursor / Trae / Codex。Reusable agent skills in the open `SKILL.md` format.

用到的 skills 集合。每个子目录是一个**独立可取用的单元**：一个 skill 把「触发条件 + 工作流程 + 模板 + 脚本」打包成一份 `SKILL.md`，拷到目标 agent 的 skills 目录下即可用。

## 单元列表

| 技能 | 适用场景 | 工作方式与产出 |
| --- | --- | --- |
| [z-context-audit](./z-context-audit/SKILL.md) | 评估仓库指令、技能和架构规范的实际价值 | 将可执行规则迁入自动检查，用开放式盲测比较成功率、质量、定位成本和安全性。保留可用的根指南，评分触顶时暂停淘汰。 |
| [z-100x-audit](./z-100x-audit/SKILL.md) | 评估提速 100 倍、删除一半代码的可行性，排查隐含不变量，或将历史缺陷归纳为属性测试 | 先确认审计范围和基线，全程只读。报告列出证据、收益估算、风险、验证方法和回滚路径。 |
| [z-feature-code](./z-feature-code/README.md) | 从 BRD、设计稿或用户说明梳理需求，或按已确认的方案继续开发 | 复核需求与方案，按切片实现。在微信开发者工具或浏览器实测当前需求，逐图复核并生成原稿对照页和需求核对报告。 |

## 安装与使用

把所需技能的完整目录复制到目标 agent 的技能目录，保留原目录名。`SKILL.md` 顶部的 `description` 描述适用场景，也可以直接在请求中点名技能。`_template/` 仅供创建新技能时复制。

- `z-context-audit` 需要 Git 和 Python 3。按[实验规程](./z-context-audit/references/protocol.md)预登记 A/B/C 组，需要评估根指南时可加空白对照 D。脚本负责登记和计分，执行环境须支持隔离与独立盲评。
- `z-100x-audit` 调用时可以指定要审计的模块和目标指标。
- `z-feature-code` 附有[六个阶段的产物与微信实测对照](./z-feature-code/README.md)、[脱敏案例](./z-feature-code/references/case-study.md)和[离线报告生成方法](./z-feature-code/references/review-artifacts.md)。按需求涉及的端查看[微信开发者工具](./z-feature-code/references/wechat-devtools.md)或[浏览器](./z-feature-code/references/browser-testing.md)实测步骤。技术方案中的流程图可用项目预览或 `mermaid-cli` 验证。

## 目录约定

每个 skill 是独立的目录：

```
work-skills/
├── README.md
└── <skill-name>/
    ├── SKILL.md          # 必需：触发条件 + 工作流程
    ├── INSTALL.md        # 推荐：跨 agent 安装指引
    ├── agents/           # 可选：宿主界面配置
    ├── scripts/          # 可选：可执行脚本
    ├── references/       # 可选：按需加载的参考文档
    ├── assets/           # 可选：模板等产出物素材
    ├── commands/         # 可选：Claude Code 斜杠命令
    └── skills/           # 可选：内部 fork 子 skill（在隔离上下文跑重活）
```

新增 skill 时，**复制 `_template/` 改名**（`cp -R _template <skill-name>`），填好 `SKILL.md` + `INSTALL.md`、删掉用不到的目录，并在上方「单元列表」表格里补一行。`_template/` 以 `_` 前缀命名，只是脚手架拷贝源，不是可加载的 skill。
