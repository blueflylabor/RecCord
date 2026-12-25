# RecCord 0.1 · 需求和验收

## 目标

一个人可能在几十个服务器和私信里写过笔记、讨论和长文，想按记忆中的片段找到它们，复制成文档，并在失去频道权限后继续访问已保存的内容。

首版选择 macOS 本机服务。保留一份可独立恢复的数据库，支持手动输入和有明确授权范围的自动读取。无需事先运行 Bot 就能整理已有的历史数据包。

## 验收条件

| 编号 | 操作 | 预期结果 | 验证 |
| --- | --- | --- | --- |
| R01 | 导入同时包含新旧格式的 ZIP | 正确识别服务器、私信、群聊、附件链接及长整型 ID | test_package_types_and_precision |
| R02 | 再次导入完全相同的包或有编辑的包 | 无重复行，保留星标，可查看被替换的内容 | test_dedup_updates_preserve_stars_and_old_text、test_history_and_revision |
| R03 | 搜索中文片段，组合日期、渠道筛选，导出超过 50 条结果 | 时间边界正确，导出覆盖全部匹配消息 | test_filters_and_dates、test_export_is_complete_and_filtered |
| R04 | 放入损坏文件、错误账号，再修复并重试 | 整批回滚，已有数据保持可读，修复后可导入 | test_invalid_archive_rolls_back_whole_batch、test_bound_owner_rejects_another_account、test_inbox_restart_and_repair |
| R05 | Bot 取得非本人内容、遇到限流或分页中断 | 非目标发言不落库，后续请求按进度恢复 | tests/test_discord.py，模拟验证 |
| R06 | 创建快照并在独立目录恢复 | SQLite 校验通过，手动快照不参与轮换，目标非空则拒绝 | test_backups_are_independent_and_rotated、test_restore_with_integrity_check_and_overwrite_guard |
| R07 | 试用示例、切回本地、模拟错误请求来源 | 示例数据独立，拒绝跨来源请求 | tests/test_server.py |

## 真实数据验收清单

以下检查须在获得本人数据包或实际 Bot 授权后进行，目前未宣称完成。

- 选取三条已知本人消息，分别来自私信、群聊、服务器。核对中文、换行、时间、会话名和原文跳转。
- 重复导入同一个包，比较消息总数与星标。换一个后续新包，验证新增发言和编辑记录。
- 在测试服务器授权一个可见频道，核对本人新发言能出现，其他作者的内容不出现。临时撤销读取权限后检查同步记录，再恢复授权。
- 如果服务端搜索不完整，记录受影响的日期范围及权限设置。使用官方包补足可获得的内容。问题报告不包含原包、明文消息、个人 ID 或密钥。

## 迭代方向

1. 根据脱敏后的真实格式样本补全边界情况，并验证 Bot 搜索结果的覆盖率。
2. 对更大资料库评估分词和索引方案，保持中文短词、标点及单字的字面搜索能力。
3. 评估可选的附件原件备份、密钥串、系统登录启动和加密异盘副本。每一项都需要独立的空间、权限与恢复测试。
