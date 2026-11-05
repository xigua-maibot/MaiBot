from contextvars import ContextVar
from dataclasses import dataclass, field
from ipaddress import ip_address
from time import monotonic
from typing import Any, Mapping
from urllib.parse import urlsplit

from src.common.logger import get_logger
from src.config.model_configs import APIProvider, OpenAICompatibleAuthType

logger = get_logger("llm_models")


@dataclass(slots=True)
class OpenAICompatibleClientConfig:
    """OpenAI 兼容客户端的基础配置。"""

    api_key: str
    base_url: str
    default_headers: dict[str, str] = field(default_factory=dict)
    default_query: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class OpenAICompatibleRequestOverrides:
    """单次请求级别的附加配置。"""

    extra_headers: dict[str, str] = field(default_factory=dict)
    extra_query: dict[str, object] = field(default_factory=dict)
    extra_body: dict[str, Any] = field(default_factory=dict)


def normalize_openai_base_url(base_url: str) -> str:
    """规范化 OpenAI 兼容接口的基础地址。

    去掉尾部斜杠，且如果缺少协议前缀则自动补全 http://。

    Args:
        base_url: 原始基础地址。

    Returns:
        str: 规范化后的地址。
    """
    base_url = base_url.strip()
    if base_url and "://" not in base_url:
        base_url = "http://" + base_url
    return base_url.rstrip("/")


def validate_image_embedding_transport(base_url: str) -> None:
    """图片二进制只通过 HTTPS 或明确的本机回环 HTTP 地址发送。"""
    parsed = urlsplit(normalize_openai_base_url(base_url))
    if parsed.scheme == "https" and parsed.hostname:
        return
    host = parsed.hostname or ""
    if parsed.scheme == "http":
        if host.lower() == "localhost":
            return
        try:
            address = ip_address(host)
        except ValueError:
            address = None
        if address is not None and address.is_loopback:
            return
    raise ValueError("图片嵌入服务必须使用 HTTPS；仅本机回环地址允许 HTTP，请修改 Provider 地址")


def _build_auth_header_value(prefix: str, api_key: str) -> str:
    """构造鉴权请求头的值。

    Args:
        prefix: 请求头前缀。
        api_key: 实际密钥。

    Returns:
        str: 拼接完成的请求头值。
    """
    normalized_prefix = prefix.strip()
    if not normalized_prefix:
        return api_key
    return f"{normalized_prefix} {api_key}"


# 多 API Key 轮询计数器：按供应商名称记录上次使用的密钥序号。
# 主循环与 WebUI 是两个事件循环，但同处一个进程共享模块级状态；
# asyncio 单线程内读取-递增不会被打断，无需加锁。
_api_key_rotation_counters: dict[str, int] = {}

# Key 冷却熔断：收到 429 后将出错 Key 短暂摘出轮询池，到期自动恢复。
# (供应商名, 密钥) -> 冷却截止时间（monotonic 时间戳）。
_api_key_cooldowns: dict[tuple[str, str], float] = {}

# 当前协程正在使用的轮询 Key。按 Task 隔离上下文，请求失败时可精确
# 定位是哪个 Key 出错，避免并发下误标其他 Key。
_current_request_key: ContextVar[str | None] = ContextVar("llm_current_api_key", default=None)

# 普通频率限流的冷却时长；配额/余额类错误（quota）按更长时间冷却。
_API_KEY_RATE_LIMIT_COOLDOWN_SECONDS = 60.0
_API_KEY_QUOTA_COOLDOWN_SECONDS = 1800.0

# 配额类错误的关键词（不区分大小写匹配）。
_QUOTA_ERROR_KEYWORDS = ("quota", "insufficient", "arrears", "配额", "余额", "欠费")


def get_provider_api_key_pool(api_provider: APIProvider) -> list[str]:
    """合并 `api_key` 与 `api_keys`，按顺序去重去空，得到可用密钥池。

    Args:
        api_provider: API 提供商配置。

    Returns:
        list[str]: 去重后的可用密钥池；至少包含 `api_key`（若非空）。
    """
    pool: list[str] = []
    for raw_key in (api_provider.api_key, *(api_provider.api_keys or [])):
        key = (raw_key or "").strip()
        if key and key not in pool:
            pool.append(key)
    return pool


def _mask_key(key: str) -> str:
    """生成用于日志展示的密钥摘要，只保留末 6 位。"""
    return f"...{key[-6:]}" if len(key) > 6 else "***"


def _pick_available_keys(api_provider: APIProvider) -> list[str]:
    """返回密钥池中未处于冷却期的 Key。"""
    now = monotonic()
    return [
        key
        for key in get_provider_api_key_pool(api_provider)
        if _api_key_cooldowns.get((api_provider.name, key), 0.0) <= now
    ]


def pick_rotated_api_key(api_provider: APIProvider) -> str | None:
    """按轮询（Round-Robin）选取本次请求使用的 API Key。

    处于冷却期的 Key 会被跳过；若密钥池内所有 Key 都在冷却中，
    返回 None 表示不做请求级鉴权覆盖（请求沿用客户端默认密钥）。

    Args:
        api_provider: API 提供商配置。

    Returns:
        str | None: 本次请求应使用的密钥；密钥池不足两个或全部冷却中时返回 None。
    """
    _current_request_key.set(None)
    pool = get_provider_api_key_pool(api_provider)
    if len(pool) <= 1:
        return None
    candidates = _pick_available_keys(api_provider)
    if not candidates:
        logger.warning(
            f"供应商 '{api_provider.name}' 的全部 {len(pool)} 个 API Key 均处于限流冷却期，本次请求沿用默认密钥"
        )
        return None
    counter = _api_key_rotation_counters.get(api_provider.name, -1)
    counter = (counter + 1) % len(candidates)
    # 记录落点时使用过滤后的索引，保证冷却恢复后仍能均匀轮换
    _api_key_rotation_counters[api_provider.name] = counter
    key = candidates[counter]
    _current_request_key.set(key)
    return key


def mark_current_api_key_rate_limited(api_provider: APIProvider, *, error_text: str) -> None:
    """将本次请求使用的 API Key 置入冷却期，冷却期内轮询不再选中它。

    仅当本次请求确实通过轮换使用了某个 Key 时才生效；配额/余额类
    错误的冷却时长长于普通频率限流。

    Args:
        api_provider: 出错的 API 提供商配置。
        error_text: 错误消息文本，用于区分配额类与普通限流。
    """
    key = _current_request_key.get()
    if not key:
        return
    lowered = (error_text or "").lower()
    if any(keyword in lowered for keyword in _QUOTA_ERROR_KEYWORDS):
        cooldown = _API_KEY_QUOTA_COOLDOWN_SECONDS
        reason = "配额类限流"
    else:
        cooldown = _API_KEY_RATE_LIMIT_COOLDOWN_SECONDS
        reason = "频率限流"
    _api_key_cooldowns[(api_provider.name, key)] = max(
        _api_key_cooldowns.get((api_provider.name, key), 0.0), monotonic() + cooldown
    )
    _current_request_key.set(None)
    logger.warning(
        f"供应商 '{api_provider.name}' 的 API Key {_mask_key(key)} 因{reason}进入冷却 {int(cooldown)} 秒，"
        f"期间轮询将跳过该密钥"
    )


def build_openai_compatible_client_config(api_provider: APIProvider) -> OpenAICompatibleClientConfig:
    """构建 OpenAI 兼容客户端配置。

    Args:
        api_provider: API 提供商配置。

    Returns:
        OpenAICompatibleClientConfig: 可直接用于初始化 SDK 客户端的配置。
    """
    default_headers = dict(api_provider.default_headers)
    default_query: dict[str, object] = dict(api_provider.default_query)
    client_api_key = api_provider.api_key

    if api_provider.auth_type == OpenAICompatibleAuthType.BEARER:
        if (
            api_provider.auth_header_name != "Authorization"
            or api_provider.auth_header_prefix.strip() != "Bearer"
        ):
            client_api_key = ""
            default_headers[api_provider.auth_header_name] = _build_auth_header_value(
                prefix=api_provider.auth_header_prefix,
                api_key=api_provider.api_key,
            )
    elif api_provider.auth_type == OpenAICompatibleAuthType.HEADER:
        client_api_key = ""
        default_headers[api_provider.auth_header_name] = _build_auth_header_value(
            prefix=api_provider.auth_header_prefix,
            api_key=api_provider.api_key,
        )
    elif api_provider.auth_type == OpenAICompatibleAuthType.QUERY:
        client_api_key = ""
        default_query[api_provider.auth_query_name] = api_provider.api_key
    elif api_provider.auth_type == OpenAICompatibleAuthType.NONE:
        client_api_key = ""

    return OpenAICompatibleClientConfig(
        api_key=client_api_key,
        base_url=normalize_openai_base_url(api_provider.base_url),
        default_headers=default_headers,
        default_query=default_query,
    )


def _extract_mapping(value: Any) -> dict[str, Any]:
    """将任意映射值规范化为普通字典。

    Args:
        value: 原始输入值。

    Returns:
        dict[str, Any]: 规范化后的字典。非映射值时返回空字典。
    """
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def split_openai_request_overrides(
    extra_params: Mapping[str, Any] | None,
    *,
    reserved_body_keys: set[str] | None = None,
) -> OpenAICompatibleRequestOverrides:
    """拆分单次请求中的头、查询参数和请求体扩展字段。

    Args:
        extra_params: 模型级别或请求级别的附加参数。
        reserved_body_keys: 由 SDK 原生参数承载、因此不应再进入 `extra_body` 的字段集合。

    Returns:
        OpenAICompatibleRequestOverrides: 拆分后的请求覆盖配置。
    """
    raw_params = dict(extra_params or {})
    extra_headers = _extract_mapping(raw_params.pop("headers", None))
    extra_query = _extract_mapping(raw_params.pop("query", None))
    extra_body = _extract_mapping(raw_params.pop("body", None))
    blocked_body_keys = reserved_body_keys or set()

    for key, value in raw_params.items():
        if key in blocked_body_keys:
            continue
        extra_body[key] = value

    return OpenAICompatibleRequestOverrides(
        extra_headers={key: str(value) for key, value in extra_headers.items()},
        extra_query=extra_query,
        extra_body=extra_body,
    )
