"""Validate settings at the persistence boundary; never include secret input in errors."""
from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class InvalidSettings(ValueError):
    pass


def http_url(value: str) -> str:
    value = value.strip().rstrip('/')
    try:
        parts = urlsplit(value)
        _ = parts.port  # Validate the optional port, including malformed values.
    except ValueError:
        raise ValueError('请输入有效的 HTTP(S) 接口地址') from None
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('接口地址需为 HTTP(S)，不能包含账号、查询参数或片段')
    if any(c.isspace() for c in value):
        raise ValueError('接口地址不能包含空白字符')
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', allow_inf_nan=False)


Short = Annotated[str, Field(max_length=256)]
Secret = Annotated[str, Field(max_length=8192)]
Address = Annotated[str, Field(max_length=2048)]


class LlmSettings(StrictModel):
    provider: Literal['anthropic', 'openai']
    base_url: Address
    api_key: Secret
    auth: Literal['x-api-key', 'bearer']
    model: Short
    review_model: Short
    vision: bool
    max_tokens: Annotated[int, Field(ge=128, le=262144)]
    temperature: Annotated[float, Field(ge=0, le=2)] | None
    timeout: Annotated[int, Field(ge=5, le=3600)]

    _url = field_validator('base_url')(http_url)

    @field_validator('model', 'review_model')
    @classmethod
    def trim_model(cls, value: str) -> str:
        return value.strip()


class TtsSettings(StrictModel):
    provider: Literal['edge', 'openai', 'none']
    voice: Short
    speed: Annotated[float, Field(ge=0.5, le=2)]
    openai_base_url: Address
    openai_api_key: Secret
    openai_model: Short
    openai_voice: Short
    concurrency: Annotated[int, Field(ge=1, le=8)]

    _url = field_validator('openai_base_url')(http_url)


class RenderSettings(StrictModel):
    fps: Literal[24, 30, 60]
    workers: Annotated[int, Field(ge=1, le=16)]


class PipelineSettings(StrictModel):
    page_concurrency: Annotated[int, Field(ge=1, le=10)]
    check_concurrency: Annotated[int, Field(ge=1, le=8)]
    page_rounds: Annotated[int, Field(ge=1, le=6)]
    review: bool


class Settings(StrictModel):
    llm: LlmSettings
    tts: TtsSettings
    render: RenderSettings
    pipeline: PipelineSettings
    preferences: Annotated[str, Field(max_length=10000)]


LABELS = {
    'llm': '大模型', 'tts': '配音', 'render': '渲染', 'pipeline': '制作', 'preferences': '创作偏好',
    'provider': '接口格式', 'base_url': '接口地址', 'api_key': 'API Key', 'auth': '鉴权方式', 'model': '模型',
    'review_model': '审片模型', 'vision': '模型能看图', 'max_tokens': '单次最长输出', 'temperature': '温度', 'timeout': '超时',
    'voice': '音色', 'speed': '语速', 'openai_base_url': '配音接口地址', 'openai_api_key': '配音 API Key',
    'openai_model': '配音模型', 'openai_voice': '配音音色', 'concurrency': '配音并行数', 'fps': '帧率', 'workers': '渲染并行数',
    'page_concurrency': '画面并行数', 'check_concurrency': '检查并行数', 'page_rounds': '检查轮数', 'review': '看图审片',
}


def validate(value: dict) -> dict:
    try:
        return Settings.model_validate(value).model_dump()
    except ValidationError as e:
        messages = []
        for err in e.errors(include_input=False, include_url=False, include_context=False):
            field = ' / '.join(LABELS.get(str(k), '未知字段') for k in err['loc'])
            messages.append(f"{field}：{err['msg']}")
        raise InvalidSettings('设置不合法：' + '；'.join(messages)) from None


def check_patch(value: dict, defaults: dict, prefix: str = '') -> None:
    """Reject unknown keys and malformed sections before the existing merge drops them."""
    for key, item in value.items():
        name = f'{prefix}{LABELS.get(key, "未知字段")}'
        if key not in defaults:
            raise InvalidSettings(f'{name}：不支持的设置项')
        if isinstance(defaults[key], dict):
            if not isinstance(item, dict):
                raise InvalidSettings(f'{name}：需要一个设置对象')
            check_patch(item, defaults[key], name + ' / ')
