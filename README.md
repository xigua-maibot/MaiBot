<div align="center">

# MaiBot (Fork)

基于上游 [`Mai-with-u/MaiBot`](https://github.com/Mai-with-u/MaiBot)（基线 `main` / `v1.3.19`）维护的个人分支，重点补充多 API Key 轮询与熔断、WebUI 批量导入模型、私网模型服务连接与 macOS 兼容性修复。

[![Upstream](https://img.shields.io/badge/Upstream-Mai--with--u%2FMaiBot-blue?style=flat-square)](https://github.com/Mai-with-u/MaiBot)
[![Base](https://img.shields.io/badge/Base-v1.3.19-8fd6a0?style=flat-square)](https://github.com/Mai-with-u/MaiBot/releases/tag/v1.3.19)
[![License](https://img.shields.io/github/license/Mai-with-u/MaiBot?label=License&color=8fd6a0&style=flat-square)](LICENSE)

</div>

---

## 与上游的差异（Local Patches）

当前相对上游 `Mai-with-u/MaiBot@main`（`v1.3.19`）的改动集中在 `local-patches` 分支，主要包括以下 4 项：

### 1. 多 API Key 轮询与 429 熔断冷却
- **密钥池轮询**：为 `APIProvider` 新增 `api_keys` 附加密钥池字段，与主 `api_key` 合并去重去空后，每次请求按 Round-Robin 轮流分发；主 `api_key` 留空时只要 `api_keys` 非空即视为已配置鉴权。
- **鉴权覆盖范围**：针对 OpenAI 兼容接口生效，按提供商配置自动覆盖 `bearer` / `header` 请求头或 `query` 查询参数。
- **429 自动熔断冷却**：请求返回 HTTP `429` 时，将本次请求实际使用的 Key 暂时摘出轮询池，到期自动恢复：
  - **配额 / 余额类错误**（匹配 `quota`、`insufficient`、`arrears`、`配额`、`余额`、`欠费`）：冷却 **30 分钟（1800 秒）**
  - **普通频率限流**：冷却 **60 秒**
  - **5xx 服务端错误**：不触发 Key 冷却
  - 若池内所有 Key 均处于冷却期，则回退沿用客户端默认密钥
- **WebUI 配置入口**：在「模型提供商」表单中新增 **附加 API Key（轮询）** 多行输入框（每行一个 Key）。

> 涉及文件：`src/config/model_configs.py`、`src/llm_models/openai_compat.py`、`src/llm_models/model_client/openai_client.py`、`src/llm_models/utils_model.py`、`dashboard/src/routes/config/modelProvider/ProviderForm.tsx`、`dashboard/src/routes/config/modelProvider/types.ts`、`dashboard/src/routes/config/modelProvider/utils.ts`

### 2. WebUI 一键批量添加模型
- **独立批量添加对话框**：模型配置菜单新增 **「一键添加厂商全部模型」**，选择供应商与模型类型（LLM / Embedding）后拉取可用模型列表，支持勾选 / 全选并批量写入。
- **下拉快捷全选添加**：在单个模型编辑弹窗的「可用模型」下拉列表中新增 **「全部添加」** 快捷项。
- **去重保护**：自动跳过同一供应商下已存在的 `model_identifier`，对全局重名模型自动追加 `(2)` 等序号后缀后触发自动保存。

> 涉及文件：`dashboard/src/routes/config/model.tsx`、`dashboard/src/routes/config/model/components/AddModelMenu.tsx`、`dashboard/src/routes/config/model/components/BulkAddModelsDialog.tsx`、`dashboard/src/routes/config/model/hooks/useModelConfig.ts`

### 3. 私网 / 本地模型服务 API 支持
- 在 WebUI 路由 `get_models_by_url` 与 `test_provider_connection` 中启用 `allow_configured_private_network=True`，允许在新建或测试模型提供商时连接回环地址与私网地址（如 Ollama、LM Studio 等本地或内网部署服务）。
- 链路本地、组播、保留地址等高危目标仍由校验逻辑拦截。

> 涉及文件：`src/webui/routers/model.py`

### 4. macOS `time.tzset()` 启动兼容修复
- 在 `raw_main()` 设置时区前增加 `hasattr(time, "tzset")` 判断，避免 macOS 环境下 Python 缺少 `time.tzset` 导致启动异常。

> 涉及文件：`src/runtime.py`

---

## 上游项目与文档

本项目核心功能、部署方式、插件系统及社区资源均遵循上游 **麦麦 MaiBot / MaiSaka**：

- **上游仓库**：[Mai-with-u/MaiBot](https://github.com/Mai-with-u/MaiBot)
- **官方文档**：[docs.mai-mai.org](https://docs.mai-mai.org)
- **部署教程**：[docs.mai-mai.org/manual](https://docs.mai-mai.org/manual/)
- **中文 / 英文原版 README**：[docs/README_CN.md](docs/README_CN.md) · [docs/README_EN.md](docs/README_EN.md)

## 协议与声明

> [!IMPORTANT]
> 使用前请阅读 [用户协议 (EULA)](EULA.md) 和 [隐私协议](PRIVACY.md)。AI 生成内容请仔细甄别。

**License**: GPL-3.0
