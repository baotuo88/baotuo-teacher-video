import pytest
from app import config, settings


@pytest.mark.parametrize('patch,field', [
    ({'pipeline': {'page_concurrency': 0}}, '画面并行数'),
    ({'pipeline': {'page_rounds': 7}}, '检查轮数'),
    ({'render': {'workers': 17}}, '渲染并行数'),
    ({'render': {'fps': 25}}, '帧率'),
    ({'tts': {'concurrency': -1}}, '配音并行数'),
    ({'llm': {'timeout': '600'}}, '超时'),
    ({'llm': {'timeout': True}}, '超时'),
    ({'llm': {'max_tokens': -100}}, '单次最长输出'),
    ({'llm': {'provider': 'wrong'}}, '接口格式'),
    ({'llm': {'base_url': 'https://user:secret@host'}}, '接口地址'),
    ({'llm': {'base_url': 'https://host?key=secret'}}, '接口地址'),
    ({'llm': {'base_url': 'https://host:bad'}}, '接口地址'),
    ({'llm': {'vision': 'yes'}}, '模型能看图'),
    ({'llm': {'unknown': 'secret'}}, '未知字段'),
    ({'tts': None}, '配音'),
    ({'pipeline': []}, '制作'),
    ({'preferences': 'x' * 10001}, '创作偏好'),
])
def test_invalid_settings_leave_saved_file_unchanged(client, saved_settings, patch, field):
    saved_settings({'api_key': 'stored-secret-123'})
    before = config.SETTINGS_FILE.read_bytes()
    r = client.put('/api/settings', json=patch)
    assert r.status_code == 400
    assert field in r.json()['detail']
    assert 'stored-secret-123' not in r.text
    assert 'user:secret' not in r.text
    assert config.SETTINGS_FILE.read_bytes() == before


def test_partial_settings_preserve_key_and_normalize_url(client, saved_settings):
    saved_settings({'api_key': 'stored-secret-123'})
    r = client.put('/api/settings', json={'llm': {'base_url': ' https://api.anthropic.com/ ', 'model': ' model-a '},
                                         'render': {'workers': 4}})
    assert r.status_code == 200, r.text
    assert settings.load()['llm']['api_key'] == 'stored-secret-123'
    assert settings.load()['llm']['model'] == 'model-a'
    assert settings.load()['llm']['base_url'] == 'https://api.anthropic.com'
    assert r.json()['render']['workers'] == 4
