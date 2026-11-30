"""Inspect and restore content versions using the same writers as ordinary editing."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from . import draw, engine, film, history, plan, store
from .jobs import manager

router = APIRouter(prefix='/api/projects/{pid}/history')


async def current(pid: str, kind: str, page: str) -> str:
    d = store.pdir(pid)
    if kind == 'storyboard':
        sb = film.read_storyboard(d)
        return history.json_content(sb) if sb else ''
    if kind == 'script':
        return history.script_content(await engine.read_script(d))
    return film.page_code(d, page) or ''


@router.get('/{kind}')
async def list_versions(pid: str, kind: str, page: str = '') -> dict:
    key = history.resource(kind, page)
    d = store.pdir(pid)
    error = ''
    try:
        content = await current(pid, kind, page)
    except engine.ToolError:
        content, error = '', '当前口播无法读取，可以选择历史版本恢复'
    return {'versions': history.listing(d, key), 'current': content, 'current_error': error, 'limit': history.KEEP}


@router.get('/{kind}/{version_id}')
def get_version(pid: str, kind: str, version_id: str, page: str = '') -> dict:
    item = history.get(store.pdir(pid), history.resource(kind, page), version_id)
    return {k: v for k, v in item.items() if k != 'digest'}


@router.post('/{kind}/{version_id}/restore')
async def restore(pid: str, kind: str, version_id: str, page: str = '') -> dict:
    key = history.resource(kind, page)
    d = store.pdir(pid)
    with manager.edit(pid):
        item = history.get(d, key, version_id)
        p = store.get(pid)
        if kind == 'storyboard':
            try:
                data = json.loads(item['content'])
                if not isinstance(data, dict) or not isinstance(data.get('pages'), list):
                    raise ValueError()
            except (ValueError, TypeError):
                raise HTTPException(400, '这个版本的分镜格式不正确') from None
            data = plan.normalize_storyboard(data, p)
            issues = plan.own_storyboard_issues(data, p)
            film.write_storyboard(d, data)
            store.update(pid, {'storyboard_status': 'draft', 'storyboard_issues': issues,
                               'storyboard_report': '', 'film_check': None})
            message = '已恢复分镜，请重新确认；现有口播和画面保留，需按内容决定是否重写。'
        elif kind == 'script':
            try:
                data = json.loads(item['content'])
                if not isinstance(data, dict) or not isinstance(data.get('title', ''), str):
                    raise ValueError()
            except (ValueError, TypeError):
                raise HTTPException(400, '这个版本的口播格式不正确') from None
            film.validate_pages(data.get('pages'))
            await film.apply_meta(d, pid, data['pages'], title=data.get('title'), recover=True)
            store.update(pid, {'script_written': True, 'script_report': '', 'script_issues': [],
                               'film_check': None, 'publish': None})
            message = '已恢复口播。请检查配音是否需要更新，并检查相关画面；成片需要重新渲染。'
        else:
            pages = await film.read_pages(d)
            if page not in {pg.get('id') for pg in pages}:
                raise HTTPException(400, '当前口播已不包含这一页，请先恢复对应口播')
            ok, why = await draw.save_code(None, d, pid, page, item['content'])
            if not ok:
                raise HTTPException(400, why)
            def reset(project):
                state = project.setdefault('pages', {}).setdefault(page, {})
                project['pages'][page] = {k: v for k, v in state.items() if k in ('extras', 'logos')}
                project['pages'][page].update(status='edited', note='已恢复历史版本，请重新质检')
                project.setdefault('thumbs', {}).pop(page, None)
                project['film_check'] = None
            store.update(pid, reset)
            message = '已恢复画面代码，请重新质检和生成缩略图；成片需要重新渲染。'
        return {'ok': True, 'message': message}
