# 本机加密配置库验证计划

验证目录使用临时 Git 检出。凭据、SSH 或 age 身份全部临时生成。真实入口使用已安装包的 CLI 和仓库 diagnostics 脚本。禁止复制真实配置、密钥、归档或服务器标识到验证目录。

| 场景 | 入口与断言 |
| --- | --- |
| 历史和恢复旧字段 | 临时文件目录迁移后，以实际预览返回的 guard 创建服务、更新用户名、比较版本和局部回滚。由新进程查询用户名、凭据版本和 history。 |
| 秘密保护、取用和剪贴板 | 真实 SQLCipher 和 age。核对普通 SQLite 拒读、错误身份拒绝、活动密钥包丢失时不回退、写入前置记录失败时不启动命令。隔离 Linux X11 使用真实系统剪贴板并在内存中查验合成值。 |
| 归档恢复及中断 | 使用实际返回的加密归档，在两个新目录分别用一把私钥恢复。复查截止序号、历史、损坏归档拒绝和旧 guard 失效。另以进程异常终止验证切换记录的回滚。 |

macOS 验证 Python 3.11 与仓库当前 Python。Linux 验证实际 ARM64 容器、SQLCipher 动态绑定和 age。实机剪贴板结果按平台记录。独立验收完成后才关闭相应验收项。

最终定向命令为 `uv run --extra vault pytest tests/test_local_vault.py tests/test_private_secrets.py tests/test_nacos_env.py tests/test_vault_role_contract.py tests/test_app_inspect.py tests/test_deploy_cli.py -q`。真实 OpenBao 用隔离容器单独启用，PostgreSQL 实例也为临时容器。

## 工作区指纹复算

按以下顺序构造 Git 路径参数：

```text
.gitignore AGENTS.md pyproject.toml uv.lock justfile mkdocs.yml config docs skills src scripts tests
```

1. 用 `git diff --binary -- <路径参数>` 的原始标准输出初始化 SHA-256。
2. 用 `git ls-files --others --exclude-standard -z -- <路径参数>` 获取未跟踪路径。按 NUL 拆分，去掉空项并按原始字节排序。
3. 每条路径依次追加路径原始字节、一个 NUL 和该文件内容的 32 字节 SHA-256 摘要。最终以十六进制输出工作区指纹。
