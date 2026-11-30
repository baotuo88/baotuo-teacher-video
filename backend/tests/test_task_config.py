"""Running jobs must not change provider, credentials or prompts after settings edits."""
import asyncio
import json

import pytest

from app import config, film, llm, plan, prompts, settings, store, task_config
from app.jobs import Manager


def test_tasks_freeze_settings_prompts_and_isolate_children(monkeypatch, tmp_path, saved_settings):
    prompt_dir = tmp_path / 'prompts'
    prompt_dir.mkdir()
    prompt = prompt_dir / 'PLANNER.md'
    prompt.write_text('old prompt')
    monkeypatch.setattr(config, 'PROMPTS_DIR', prompt_dir)
    saved_settings({'provider': 'openai', 'api_key': 'old-secret', 'model': 'old-model', 'review_model': 'old-review'})
    settings.save({'preferences': 'old preference', 'tts': {'voice': 'old voice'}})
    a, b = store.create({'topic': 'a'}), store.create({'topic': 'b'})
    seen = []

    async def fake_call(cfg, model, system, msgs, max_tokens):
        seen.append((model, cfg['api_key'], cfg['base_url']))
        return llm.Reply('ok')
    monkeypatch.setattr(llm, '_call_openai', fake_call)

    async def run():
        manager = Manager()
        gate = asyncio.Event()
        observed = []
        async def first(job):
            await gate.wait()
            # Child tasks inherit the parent's frozen creation settings.
            await asyncio.gather(llm.chat('s', [], review=True), llm.chat('s', []))
            observed.append((plan._prefs(), film.tts_cfg({})['voice'], prompts._read('PLANNER.md')))
            mutable = task_config.current()
            mutable['llm']['model'] = 'mutated'
            assert task_config.current()['llm']['model'] == 'old-model'
        old = manager.start(a['id'], 'script', first, options={'fps': 24, 'api_key': 'do-not-record'})
        persisted = store.get(a['id'])['jobs'][0]
        assert persisted['status'] == 'running'
        assert persisted['config_snapshot']['options'] == {'fps': 24}
        saved_settings({'provider': 'openai', 'api_key': 'new-secret', 'model': 'new-model', 'review_model': ''})
        settings.save({'preferences': 'new preference', 'tts': {'voice': 'new voice'}, 'pipeline': {'page_concurrency': 7}})
        prompt.write_text('new prompt')
        async def second(job):
            await llm.chat('s', [])
            assert prompts._read('PLANNER.md') == 'new prompt'
        new = manager.start(b['id'], 'script', second)
        assert old.config_snapshot['prompt_version'] != new.config_snapshot['prompt_version']
        assert manager.llm.size() == 7  # Global resource cap remains live.
        assert task_config.current()['llm']['model'] == 'new-model'  # Request context is not contaminated.
        gate.set()
        await asyncio.gather(old.task, new.task)
        assert old.status == new.status == 'done'
        assert observed == [('old preference', 'old voice', 'old prompt')]
        for project in (a, b):
            text = json.dumps(store.get(project['id'])['jobs'])
            assert 'old-secret' not in text and 'new-secret' not in text
            assert 'api_key' not in text
    asyncio.run(run())
    assert sorted((x[0], x[1]) for x in seen) == [('new-model', 'new-secret'), ('old-model', 'old-secret'), ('old-review', 'old-secret')]


def test_retry_keeps_start_configuration(monkeypatch, saved_settings):
    saved_settings({'provider': 'openai', 'model': 'original', 'api_key': 'original-key'})
    project = store.create({'topic': 'retry'})
    attempts = []
    async def call(cfg, model, *args):
        attempts.append((model, cfg['api_key']))
        if len(attempts) == 1:
            saved_settings({'model': 'replacement', 'api_key': 'replacement-key'})
            raise llm._Retry('retry')
        return llm.Reply('ok')
    async def no_sleep(_):
        pass
    monkeypatch.setattr(llm, '_call_openai', call)
    monkeypatch.setattr(llm.asyncio, 'sleep', no_sleep)
    async def invoke(job):
        await llm.chat('s', [])
        return 'ok'
    async def run():
        job = Manager().start(project['id'], 'script', invoke)
        await job.task
        assert job.status == 'done'
    asyncio.run(run())
    assert attempts == [('original', 'original-key')] * 2


@pytest.mark.parametrize('cancel', [True, False])
def test_failed_or_cancelled_jobs_do_not_leak_context(cancel, saved_settings):
    saved_settings({'model': 'first'})
    project = store.create({'topic': 'cleanup'})
    async def run():
        started = asyncio.Event()
        async def fn(job):
            started.set()
            if cancel:
                await asyncio.Event().wait()
            raise ValueError('intentional')
        manager = Manager()
        job = manager.start(project['id'], 'check', fn)
        await started.wait()
        if cancel:
            manager.cancel(job.id)
        await job.task
        assert job.status == ('cancelled' if cancel else 'failed')
        saved_settings({'model': 'second'})
        assert task_config.current()['llm']['model'] == 'second'
        assert manager.current(project['id']) is None
        assert store.get(project['id'])['jobs'][0]['status'] == job.status
    asyncio.run(run())


def test_frozen_prompt_listing_survives_file_removal(monkeypatch, tmp_path):
    monkeypatch.setattr(config, 'PROMPTS_DIR', tmp_path)
    source = tmp_path / 'LIB.md'
    source.write_text('captured')
    snap = task_config.capture()
    source.unlink()
    (tmp_path / 'NEW.md').write_text('new')
    token = task_config._active.set(snap)
    try:
        assert task_config.read(source) == 'captured'
        assert task_config.exists(source)
        assert task_config.files(tmp_path, '*.md') == [source]
        with pytest.raises(FileNotFoundError):
            task_config.read(tmp_path / 'NEW.md')
    finally:
        task_config._active.reset(token)


def test_project_creation_parameters_cannot_change_during_job(client):
    from app.jobs import manager
    project = store.create({'topic': 'original'})
    async def start():
        async def work(job):
            await asyncio.Event().wait()
        return manager.start(project['id'], 'script', work)
    with client:
        job = client.portal.call(start)
        try:
            response = client.patch(f"/api/projects/{project['id']}", json={'topic': 'changed', 'voice': {'speed': 1.5}})
            assert response.status_code == 409
            assert store.get(project['id'])['topic'] == 'original'
        finally:
            async def finish():
                manager.cancel(job.id)
                await job.task
            client.portal.call(finish)
    assert client.patch(f"/api/projects/{project['id']}", json={'topic': 'changed'}).status_code == 200
