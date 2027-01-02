# 贡献指南与轻量 CLA

> 创建日：2026-12-04 ｜ 依据决策：`docs/决策账本.md`（该文件不入库、外部不可核）D18
> 适用范围：向本仓库提交代码、文档、规则集或数据的任何外部贡献者。

## 1. 提交前

- 代码与可执行规则集按 GNU AGPL-3.0 授权；作者原创文档与标注数据按 CC BY-SA 4.0 授权。提交贡献即表示你同意以相应许可分发。
- 不要在贡献中夹带来源不明或许可不兼容的代码、新闻全文或第三方数据。不确定时先开 issue 询问。
- 代码改动请先跑相关测试：
  - `python tests/run_dep_direction_test.py`
  - `python tests/run_m0_regression.py`
  - `python tests/run_m1_guard_test.py`
  - `python tests/run_snapshot_contract_test.py`
  - `python tests/run_docs_consistency_test.py`
- 不要修改 `chains/*.yaml` 的 `judgement`、`project_budget.json` 或运行账本；这些属预注册纪律资产。

## 2. 轻量 CLA（非排他性版权授权）

> 流程状态：待启用。触发条件：第一个外部 PR。启用前不接受外部代码合并；启用方式（DCO sign-off 或 CLA Assistant）由维护者在触发时确定。

流程启用后，外部贡献在合并前须同意以下条款。你保留自己贡献的著作权；你授予维护者（An0319，及其继承者与受让人）一项**非排他、全球范围、永久、不可撤销、免许可费**的版权授权，允许其：

1. 使用、复制、修改、改编、合并、发布、分发你的贡献；
2. 以 GNU AGPL-3.0 分发你的贡献；
3. 以其他许可（包括商业许可）分发你的贡献，或将其纳入商业双许可安排；
4. 再许可上述权利。

你同时确认：

- 贡献是你原创，或你已取得足以作出上述授权的权利；
- 贡献不包含未经授权复制的第三方代码、文本或数据；
- 如贡献涉及专利，你授予维护者一项非排他、全球范围、永久、不可撤销、免许可费的专利许可，用于实施和分发该贡献；
- 贡献按「现状」提供，不附带任何明示或默示担保。

## 3. 如何表示同意

在 Pull Request 描述或评论中写下一句：

```text
I agree to the OmniNexus CLA (CONTRIBUTING.md).
```

流程启用后，维护者按该声明合并；启用前不接受外部代码合并。

## 4. 管理员一次性设置（无法由文件完成）

仓库管理员需在 GitHub 的 `Settings -> Branches -> Branch protection rules` 中，把
`CLA Gate / cla` 勾选为 required status check。不要勾选 **Include administrators**：
白名单已覆盖维护者与机器人账号，保留管理员在 Actions 故障或紧急修复时的绕过能力，
避免维护者被自己的闸门锁死。

## 5. 说明

- 本 CLA 是轻量模板，不构成法律意见；如贡献方需要另行签署协议，请通过仓库 issue 联系维护者。
- 维护者保留不接受任何贡献的权利。
- 本项目名称与标识只用于指认官方版本，不授予商标使用权；标识图形文件本身按所在目录的许可分发，边界见 `NOTICE` 第七节。
