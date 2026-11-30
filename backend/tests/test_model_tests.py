"""Connection and image tests select the requested model and verify image content."""
import json
import struct
import zlib

import pytest

from app import llm


@pytest.mark.parametrize('provider', ['openai', 'anthropic'])
@pytest.mark.parametrize('target, review, expected', [('main', 'critic', 'writer'), ('review', 'critic', 'critic'), ('review', '', 'writer')])
def test_model_selection(client, saved_settings, monkeypatch, provider, target, review, expected):
    saved_settings({'provider': provider, 'model': 'writer', 'review_model': 'saved-critic', 'api_key': 'secret'})
    async def call(cfg, model, system, msgs, max_tokens):
        assert model == expected
        assert max_tokens == 300 and not msgs[0].images
        return llm.Reply('连接成功')
    monkeypatch.setattr(llm, f'_call_{provider}', call)
    response = client.post('/api/settings/test-llm', json={'target': target, 'review_model': review})
    assert response.status_code == 200
    assert response.json()['ok'] is True and response.json()['model'] == expected


@pytest.mark.parametrize('provider', ['openai', 'anthropic'])
@pytest.mark.parametrize('result', ['correct', 'wrong', 'prose', 'empty'])
def test_image_verification(client, saved_settings, monkeypatch, provider, result):
    saved_settings({'provider': provider, 'model': 'writer', 'review_model': 'critic', 'api_key': 'secret'})
    images = []
    async def call(cfg, model, system, msgs, max_tokens):
        assert model == 'critic'
        image = msgs[0].images[0]
        images.append(image)
        # Read pixels, not the prompt: answer must depend on the transmitted image.
        data = image.read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n'
        offset, compressed = 8, b''
        while offset < len(data):
            size = struct.unpack('!I', data[offset:offset + 4])[0]
            if data[offset + 4:offset + 8] == b'IDAT':
                compressed += data[offset + 8:offset + 8 + size]
            offset += size + 12
        row = zlib.decompress(compressed)
        colors = {(240, 20, 20): 'red', (20, 190, 20): 'green', (20, 20, 240): 'blue',
                  (245, 230, 10): 'yellow', (0, 0, 0): 'black', (255, 255, 255): 'white'}
        answer = [colors[tuple(row[1 + i * 240:4 + i * 240])] for i in range(3)]
        if result == 'correct':
            return llm.Reply(json.dumps({'colors': answer}))
        if result == 'wrong':
            return llm.Reply(json.dumps({'colors': list(reversed(answer))}))
        return llm.Reply('连接成功' if result == 'prose' else '')
    monkeypatch.setattr(llm, f'_call_{provider}', call)
    response = client.post('/api/settings/test-llm', json={'target': 'review', 'vision_test': True})
    assert response.status_code == (400 if result == 'empty' else 200)
    if result != 'empty':
        assert response.json()['ok'] is (result == 'correct')
    assert images and not images[0].exists()


def test_errors_do_not_echo_credentials(client, saved_settings, monkeypatch):
    saved_settings({'provider': 'openai', 'api_key': 'private-credential'})
    async def call(*args):
        raise llm.LLMError('HTTP 403 request api_key=private-credential')
    monkeypatch.setattr(llm, '_call_openai', call)
    response = client.post('/api/settings/test-llm', json={'target': 'review'})
    assert response.status_code == 400
    assert '403' in response.text and 'private-credential' not in response.text


@pytest.mark.parametrize('payload', [{'target': 'unknown'}, {'vision_test': 'true'}, {'model': 123}, {'timeout': 999999}])
def test_bad_test_parameters(client, payload, saved_settings, monkeypatch):
    saved_settings({'api_key': 'secret'})
    async def unexpected(*args):
        pytest.fail('invalid input must not call a vendor')
    monkeypatch.setattr(llm, '_call_anthropic', unexpected)
    assert client.post('/api/settings/test-llm', json=payload).status_code == 400


def test_timeout_is_reported_without_upstream_detail(client, saved_settings, monkeypatch):
    saved_settings({'api_key': 'private-key'})
    async def call(*args):
        raise TimeoutError('private-key')
    monkeypatch.setattr(llm, '_call_anthropic', call)
    response = client.post('/api/settings/test-llm', json={'target': 'review', 'vision_test': True})
    assert response.status_code == 400
    assert '超时' in response.text and 'private-key' not in response.text
