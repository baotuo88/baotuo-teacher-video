import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import draw, engine, film, history, store
from app.jobs import manager
from conftest import needs_node


@pytest.fixture
def project(monkeypatch):
    p = store.create({'topic': 'versions'})
    async def timeline(*args):
        return {'duration': 5, 'pages': []}
    async def script_tool(*args):
        return None
    async def lint(*args):
        return []
    monkeypatch.setattr(engine, 'timeline', timeline)
    monkeypatch.setattr(engine, 'script_tool', script_tool)
    monkeypatch.setattr(engine, 'storyboard_lint', lint)
    return p['id'], store.pdir(p['id'])


def test_history_is_deduplicated_and_bounded(project):
    _, d = project
    for i in range(history.KEEP + 5):
        history.record(d, 'script', str(i), 'test')
        history.record(d, 'script', str(i), 'duplicate')
    entries = history.listing(d, 'script')
    assert len(entries) == history.KEEP
    assert 'content' not in entries[0]
    assert history.get(d, 'script', entries[0]['id'])['content'] == str(history.KEEP + 4)


def test_legacy_storyboard_is_preserved_and_restore_can_be_undone(client, project):
    pid, d = project
    old = {'title': 'old', 'pages': [{'id': 'p01', 'beats': []}]}
    (d / 'storyboard.json').write_text(json.dumps(old))
    new = dict(old, title='new')
    r = client.put(f'/api/projects/{pid}/storyboard', json={'storyboard': new})
    assert r.status_code == 200
    entries = history.listing(d, 'storyboard')
    assert len(entries) == 2
    previous = entries[-1]['id']
    store.update(pid, {'storyboard_status': 'approved', 'storyboard_report': 'old report'})
    r = client.post(f'/api/projects/{pid}/history/storyboard/{previous}/restore')
    assert r.status_code == 200
    assert film.read_storyboard(d)['title'] == 'old'
    assert store.get(pid)['storyboard_status'] == 'draft'
    assert not store.get(pid)['storyboard_report']
    newer = entries[0]['id']
    assert client.post(f'/api/projects/{pid}/history/storyboard/{newer}/restore').status_code == 200
    assert film.read_storyboard(d)['title'] == 'new'


@needs_node
def test_script_restore_retains_current_settings_and_detects_stale_voice(client, project):
    pid, d = project
    old = [{'id': 'p01', 'cues': ['old words']}]
    new = [{'id': 'p01', 'cues': ['new words']}]
    assert client.put(f'/api/projects/{pid}/script', json={'pages': old}).status_code == 200
    assert client.put(f'/api/projects/{pid}/script', json={'pages': new}).status_code == 200
    entries = history.listing(d, 'script')
    assert len(entries) == 2
    from app.voice import signature
    store.update(pid, {'voice_sig': signature(new), 'script_report': 'old report', 'publish': {'titles': {}}})
    (d / 'voice.js').write_text('/* previous voice */')
    assert client.post(f'/api/projects/{pid}/history/script/{entries[-1]["id"]}/restore').status_code == 200
    data = asyncio.run(engine.read_script(d))
    assert data['PAGES'] == old
    assert data['META']['style'] == 'whiteboard'
    assert 'voice' not in data['META']
    assert film.voice_status(d, store.get(pid), old) == 'stale'
    assert store.get(pid)['publish'] is None
    assert len(history.listing(d, 'script')) == 3


@needs_node
def test_raw_script_edit_preserves_old_version_and_invalid_input_does_not_write(client, project):
    pid, d = project
    engine.write_script(d, {'title': 'before'}, [{'id': 'p01', 'cues': ['before']}])
    before = (d / 'script.js').read_bytes()
    assert client.put(f'/api/projects/{pid}/script', json={'raw': 'invalid syntax !!!'}).status_code == 400
    assert (d / 'script.js').read_bytes() == before
    raw = "globalThis.SCRIPT = {META:{title:'after',look:'kept'},PAGES:[{id:'p01',cues:['after']}]};"
    assert client.put(f'/api/projects/{pid}/script', json={'raw': raw}).status_code == 200
    entries = history.listing(d, 'script')
    assert len(entries) == 2
    assert json.loads(history.get(d, 'script', entries[-1]['id'])['content'])['pages'][0]['cues'] == ['before']
    assert asyncio.run(engine.read_script(d))['META']['look'] == 'kept'


@needs_node
def test_page_restore_resets_stale_checks_and_invalid_edit_preserves_code(client, project):
    pid, d = project
    engine.write_script(d, {}, [{'id': 'p01', 'cues': ['words']}])
    old = "ENGINE.visual('p01', (P) => { /* old */ });\n"
    new = "ENGINE.visual('p01', (P) => { /* new */ });\n"
    for code in (old, new):
        assert client.put(f'/api/projects/{pid}/pages/p01/code', json={'code': code}).status_code == 200
    assert client.put(f'/api/projects/{pid}/pages/p01/code', json={'code': "ENGINE.visual('p01', (P) => { !!!!! });"}).status_code == 400
    assert film.page_code(d, 'p01') == new
    assert len(history.listing(d, 'pages/p01')) == 2
    store.update(pid, {'pages': {'p01': {'status': 'ok', 'issues': ['old'], 'sheet': 'old.jpg'}}, 'thumbs': {'p01': 42}, 'film_check': {'bad': []}})
    old_id = history.listing(d, 'pages/p01')[-1]['id']
    r = client.post(f'/api/projects/{pid}/history/page/{old_id}/restore?page=p01')
    assert r.status_code == 200
    assert film.page_code(d, 'p01') == old
    p = store.get(pid)
    assert p['pages']['p01']['status'] == 'edited'
    assert 'issues' not in p['pages']['p01'] and 'sheet' not in p['pages']['p01']
    assert 'p01' not in p['thumbs'] and p['film_check'] is None


def test_restore_and_manual_edits_refuse_running_jobs(client, project):
    pid, d = project
    film.write_storyboard(d, {'pages': [], 'title': 'one'})
    version = history.listing(d, 'storyboard')[0]['id']
    manager.running[pid] = SimpleNamespace(status='running', label='test')
    try:
        assert client.post(f'/api/projects/{pid}/history/storyboard/{version}/restore').status_code == 409
        assert client.put(f'/api/projects/{pid}/storyboard', json={'storyboard': {'pages': []}}).status_code == 409
        assert client.put(f'/api/projects/{pid}/script', json={'pages': []}).status_code == 409
        assert client.put(f'/api/projects/{pid}/pages/p01/code', json={'code': ''}).status_code == 409
    finally:
        manager.running.pop(pid, None)


def test_edit_reservation_blocks_job_and_other_edit(project):
    pid, _ = project
    with manager.edit(pid):
        with pytest.raises(HTTPException) as err:
            manager.start(pid, 'script', None)
        assert err.value.status_code == 409
        with pytest.raises(HTTPException):
            with manager.edit(pid):
                pytest.fail('second edit must not enter')
    assert pid not in manager.edits


def test_history_cannot_read_another_project_or_traverse(client, project):
    pid, d = project
    history.record(d, 'storyboard', '{"pages":[]}', 'test')
    version = history.listing(d, 'storyboard')[0]['id']
    other = store.create({'topic': 'other'})['id']
    assert client.get(f'/api/projects/{other}/history/storyboard/{version}').status_code == 404
    assert client.get(f'/api/projects/{pid}/history/page/{version}?page=../script').status_code == 400
    assert client.get(f'/api/projects/{pid}/history/settings').status_code == 400


def test_corrupted_history_is_not_restored(client, project):
    pid, d = project
    history.record(d, 'storyboard', '{"pages":[]}', 'test')
    version = history.listing(d, 'storyboard')[0]['id']
    f = d / '.studio/history/storyboard' / f'{version}.json'
    doc = json.loads(f.read_text())
    doc['content'] = 'tampered'
    f.write_text(json.dumps(doc))
    assert client.post(f'/api/projects/{pid}/history/storyboard/{version}/restore').status_code == 404


def test_oversized_history_cannot_overwrite_old_storyboard(project, monkeypatch):
    _, d = project
    film.write_storyboard(d, {'pages': []})
    before = (d / 'storyboard.json').read_bytes()
    monkeypatch.setattr(history, 'MAX_BYTES', 100)
    with pytest.raises(HTTPException) as err:
        film.write_storyboard(d, {'pages': [], 'title': 'x' * 200})
    assert err.value.status_code == 413
    assert (d / 'storyboard.json').read_bytes() == before


@needs_node
def test_broken_current_script_can_be_recovered_without_losing_raw_content(client, project):
    pid, d = project
    valid = {'title': 'recovered', 'pages': [{'id': 'p01', 'cues': ['hello']}]}
    history.record(d, 'script', history.json_content(valid), 'saved')
    version = history.listing(d, 'script')[0]['id']
    (d / 'script.js').write_text('broken syntax !!!')
    assert client.get(f'/api/projects/{pid}/history/script').json()['current_error']
    assert client.post(f'/api/projects/{pid}/history/script/{version}/restore').status_code == 200
    assert asyncio.run(engine.read_script(d))['PAGES'] == valid['pages']
    assert any('broken syntax' in history.get(d, 'script', v['id'])['content'] for v in history.listing(d, 'script'))


@needs_node
def test_page_write_rolls_back_if_metadata_update_fails(project, monkeypatch):
    pid, d = project
    old = "ENGINE.visual('p01', (P) => { /* old */ });\n"
    f = d / 'pages/p01.js'
    f.write_text(old)
    store.set_page(pid, 'p01', status='done', extras=['original'])
    async def fail(*a, **kw):
        raise engine.ToolError('metadata failed')
    monkeypatch.setattr(film, 'apply_meta', fail)
    with pytest.raises(engine.ToolError):
        asyncio.run(draw.save_code(None, d, pid, 'p01', "ENGINE.visual('p01', (P) => { /* new */ });"))
    assert f.read_text() == old
    assert store.get(pid)['pages']['p01']['extras'] == ['original']
