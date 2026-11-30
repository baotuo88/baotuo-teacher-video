from types import SimpleNamespace

import pytest

from app import config, engine, film, preflight, settings, store
from app.jobs import manager


@pytest.fixture
def ready(tmp_path, monkeypatch, saved_settings):
    prompts = tmp_path / 'prompts'
    prompts.mkdir()
    for name in ('PLANNER.md', 'LIB.md', 'PAGE.md', 'API.md', 'REVIEW.md'):
        (prompts / name).write_text('fixture')
    engine_dir = tmp_path / 'engine'
    (engine_dir / 'node_modules').mkdir(parents=True)
    (engine_dir / 'tools').mkdir()
    for name in ('storyboard-lint.mjs', 'pages.mjs', 'script.mjs', 'check.mjs', 'snap.mjs', 'lint.mjs', 'render.mjs', 'publish.mjs'):
        (engine_dir / 'tools' / name).write_text('fixture')
    monkeypatch.setattr(config, 'ENGINE_DIR', engine_dir)
    chrome = tmp_path / 'chrome'
    chrome.write_text('fixture')
    chrome.chmod(0o700)
    monkeypatch.setattr(config, 'PROMPTS_DIR', prompts)
    monkeypatch.setattr(config, 'CHROME', str(chrome))
    monkeypatch.setattr(preflight, 'executable', lambda value: bool(value and value != 'missing'))
    saved_settings({'api_key': 'secret-do-not-expose'}, {'provider': 'none'})
    p = store.create({'topic': 'test'})
    d = store.pdir(p['id'])
    film.write_storyboard(d, {'pages': [{'id': 'p01', 'beats': []}]})
    engine.write_script(d, {'title': 'test'}, [{'id': 'p01', 'cues': ['hello']}])
    store.update(p['id'], {'script_written': True, 'storyboard_status': 'approved'})
    return p['id']


@pytest.mark.parametrize('action', ['storyboard/generate', 'script/generate', 'voice/generate', 'pages/generate', 'check', 'render', 'publish', 'auto'])
def test_ready_stage_has_no_blockers(client, ready, action):
    response = client.post(f'/api/projects/{ready}/preflight', json={'action': action})
    assert response.status_code == 200
    assert response.json()['ok'], response.json()
    assert 'secret-do-not-expose' not in response.text
    assert manager.current(ready) is None


def test_missing_key_blocks_actual_job_start(client, ready, monkeypatch):
    current = settings.load()
    current['llm']['api_key'] = ''
    monkeypatch.setattr(settings, 'load', lambda: current)
    monkeypatch.setattr(manager, 'start', lambda *a, **kw: pytest.fail('must not start job'))
    r = client.post(f'/api/projects/{ready}/pages/generate')
    assert r.status_code == 400 and 'API Key' in r.json()['detail']


def test_render_does_not_require_llm_key(client, ready, monkeypatch):
    s = settings.load()
    s['llm']['api_key'] = ''
    monkeypatch.setattr(settings, 'load', lambda: s)
    assert client.post(f'/api/projects/{ready}/preflight', json={'action': 'render'}).json()['ok']


def test_missing_browser_blocks_drawing_but_not_storyboard(client, ready, monkeypatch):
    monkeypatch.setattr(config, 'CHROME', None)
    assert not preflight.inspect(ready, 'pages')['ok']
    assert preflight.inspect(ready, 'storyboard')['ok']


def test_auto_stops_at_approval_before_requiring_browser(ready, monkeypatch):
    store.update(ready, {'storyboard_status': 'draft'})
    monkeypatch.setattr(config, 'CHROME', None)
    result = preflight.inspect(ready, 'auto')
    assert result['ok']
    assert any(c['id'] == 'approval' and c['status'] == 'warn' for c in result['checks'])
    assert not preflight.inspect(ready, 'auto', {'skip_approval': True})['ok']


def test_missing_prompts_and_script_are_explained(ready):
    (config.PROMPTS_DIR / 'PAGE.md').unlink()
    store.update(ready, {'script_written': False})
    result = preflight.inspect(ready, 'pages')
    errors = ' '.join(c['message'] for c in result['checks'] if c['status'] == 'error')
    assert 'PAGE.md' in errors and '口播' in errors


@pytest.mark.parametrize('options', [{'workers': 0}, {'fps': 31}, {'subs': 'yes'}, {'workers': '3'}])
def test_render_overrides_cannot_bypass_checks(client, ready, monkeypatch, options):
    monkeypatch.setattr(manager, 'start', lambda *a, **kw: pytest.fail('must not start job'))
    r = client.post(f'/api/projects/{ready}/render', json=options)
    assert r.status_code == 400


def test_valid_render_starts_after_check(client, ready, monkeypatch):
    calls = []
    def start(pid, kind, fn, label, options=None):
        calls.append((pid, kind, options))
        return SimpleNamespace(summary=lambda: {'id': 'job'})
    monkeypatch.setattr(manager, 'start', start)
    assert client.post(f'/api/projects/{ready}/render', json={'fps': 24, 'workers': 1}).status_code == 200
    assert calls == [(ready, 'render', {'fps': 24, 'workers': 1})]


def test_project_voice_override_is_validated(ready):
    store.update(ready, {'voice': {'concurrency': 999}})
    assert not preflight.inspect(ready, 'voice')['ok']


def test_invalid_action_is_rejected(client, ready):
    assert client.post(f'/api/projects/{ready}/preflight', json={'action': '../../settings'}).status_code == 400
