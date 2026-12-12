# MechEDA-Sync 异常与降级拦截证据集（Error & Warning Corpus）

> **设计参考**：对齐嘉立创官方 `easyeda-eprj3-skill/test/corpus/format.json` 单一最小篡改语料范式。  
> **覆盖率**：100% 覆盖 `src/errors.py` 中定义的全部 **8 类阻断错误码（`ERR_*`，退出码 10–17）** 与 **2 类降级告警码（`WARN_*`）**，共 **14 个自动化拦截用例**。  
> **一键验证命令**：`pytest tests/test_error_corpus.py -v`

---

## 一、 拦截矩阵总览

| # | 语料 ID | 类别 | 注入异常 / 边界条件 | 预期错误/告警码 | 退出码 | 自动处理策略 |
| :---: | :--- | :--- | :--- | :---: | :---: | :--- |
| 1 | `err10-missing-outline` | EDA 板框 | 删除 Layer 11 封闭 `POLY` 板框 | `ERR_INVALID_OR_MISSING_OUTLINE` | `10` | 立即中止，提示检查板框闭合性 |
| 2 | `err10-corrupt-epcb2-line` | EDA 格式 | `.epcb2` 存在截断/非法 JSON 行 | `ERR_INVALID_OR_MISSING_OUTLINE` | `10` | 严禁静默跳过，立即阻断并定位行号 |
| 3 | `err11-fpc-substrate` | 几何边界 | `boardMaterial` 为 FPC 柔性基材 | `ERR_UNSUPPORTED_BOARD_GEOMETRY` | `11` | 明确拒绝超出刚性单板支持边界的工程 |
| 4 | `err11-non-orthogonal-polygon` | 几何边界 | 斜边异形五边形板框（未启用降级） | `ERR_UNSUPPORTED_BOARD_GEOMETRY` | `11` | 防 OpenCASCADE 止口 Offset 自交崩溃，提示 `--envelope-box` 边界 |
| 5 | `err11-multi-board-panel` | 几何边界 | 多板拼板（`board_count > 1`） | `ERR_UNSUPPORTED_BOARD_GEOMETRY` | `11` | 拒绝拼板输入，要求拆分单板后建壳 |
| 6 | `err12-routed-level2-no-ripup` | 回写安全 | 已布线板执行 Level 2 移动但无 `--allow-ripup` | `ERR_ROUTED_BOARD_UNSAFE_MOVE` | `12` | 保护已布线铜箔，防止 DRC 爆炸 |
| 7 | `err13-resin-snapfit-strain-overflow` | 工艺阻断 | 光敏树脂 9000R 卡扣应变越界（`A19`） | `ERR_PROCESS_CONSTRAINT_BLOCKER` | `13` | 阻断脆性树脂卡扣，强制改用螺丝柱 |
| 8 | `err14-lceda-cli-missing` | CLI 可用性 | `lceda-pro` 路径不存在或不可达 | `ERR_LCEDA_CLI_UNAVAILABLE` | `14` | 标记 `retryable=true`，提示运行 `mecheda doctor` |
| 9 | `err15-override-unknown-key` | Schema 防护 | `case_override.yaml` 含未声明键 | `ERR_SCHEMA_VALIDATION_FAILED` | `15` | 严格白名单拒绝，防止参数拼写错误静默失效 |
| 10 | `err15-tampered-lineage-sha256` | 血缘防篡改 | CAD 生成后篡改 `shell_spec.json` | `ERR_SCHEMA_VALIDATION_FAILED` | `15` | `verify` 校验 SHA-256 血缘链不一致立即阻断 |
| 11 | `err16-compact-infeasible-tall-comp` | 求解无解 | 60 mm 超高器件强制 `compact -20%` | `ERR_NO_FEASIBLE_SOLUTION` | `16` | 明确报与 `A02/C04` 冲突，绝不硬凑非法参数 |
| 12 | `err17-cad-bad-out-dir-file` | CAD 导出 | CAD 输出目录被常规文件占用 | `ERR_CAD_EXPORT_FAILED` | `17` | 清理临时区并原子失败，不留残缺工件 |
| 13 | `warn-estimated-height-degradation` | 降级门禁 | 器件缺失 3D 高度触发估算回退 | `WARN_HEIGHT_FALLBACK_ESTIMATED` | `0` | 自动抬升 `top_z >= 0.80 mm`，报告最高仅判 `passed_with_warnings` |
| 14 | `warn-ambiguous-interior-connector` | 歧义告警 | 板内非贴边接插件 `J9` | `WARN_AMBIGUOUS_CONNECTOR` | `0` | 提示在 `case_override.yaml` 中显式指定 `cutout` 或 `ignore` |

---

## 二、 语料源文件与自动化测试

- 声明式语料清单：[tests/corpus/illegal.json](../../tests/corpus/illegal.json)
- 参数化自动化测试：[tests/test_error_corpus.py](../../tests/test_error_corpus.py)
