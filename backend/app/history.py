"""Bounded, project-local content versions. No credentials or task configuration are archived."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path

from fastapi import HTTPException

KEEP = 20
MAX_BYTES = 2 * 1024 * 1024
PAGE_ID = re.compile(r'^[A-Za-z0-9_-]{1,80}$')
VERSION_ID = re.compile(r'^[0-9a-f]{32}$')


def resource(kind: str, page: str = '') -> str:
    if kind in ('storyboard', 'script') and not page:
        return kind
    if kind == 'page' and PAGE_ID.fullmatch(page):
        return f'pages/{page}'
    raise HTTPException(400, '版本类型或页面 ID 不正确')


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        tmp.write_text(content, 'utf-8')
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _folder(d: Path, key: str) -> Path:
    # Only keys returned by resource() are accepted, including at internal call sites.
    if key not in ('storyboard', 'script'):
        if not key.startswith('pages/') or not PAGE_ID.fullmatch(key[6:]):
            raise HTTPException(400, '版本类型或页面 ID 不正确')
    return d / '.studio' / 'history' / key


def _read(path: Path) -> dict | None:
    try:
        if path.stat().st_size > MAX_BYTES * 6 + 8192:
            return None
        item = json.loads(path.read_text('utf-8'))
        if not isinstance(item, dict) or not VERSION_ID.fullmatch(str(item.get('id', ''))):
            return None
        if not isinstance(item.get('created'), (int, float)) or not isinstance(item.get('content'), str):
            return None
        if len(item['content'].encode()) > MAX_BYTES:
            return None
        if hashlib.sha256(item['content'].encode()).hexdigest() != item.get('digest'):
            return None
        return item
    except (OSError, ValueError):
        return None


def _entries(d: Path, key: str) -> list[dict]:
    result = [item for f in _folder(d, key).glob('*.json') if (item := _read(f)) is not None]
    return sorted(result, key=lambda item: (item['created'], item['id']), reverse=True)


def listing(d: Path, key: str) -> list[dict]:
    return [{k: v for k, v in item.items() if k not in ('content', 'digest')} for item in _entries(d, key)]


def get(d: Path, key: str, version_id: str) -> dict:
    if not VERSION_ID.fullmatch(version_id):
        raise HTTPException(404, '找不到这个版本')
    item = _read(_folder(d, key) / f'{version_id}.json')
    if not item:
        raise HTTPException(404, '找不到这个版本，可能已被清理或文件损坏')
    return item


def record(d: Path, key: str, content: str, reason: str) -> None:
    size = len(content.encode('utf-8'))
    if size > MAX_BYTES:
        raise HTTPException(413, '内容超过 2MB，无法建立安全版本，请缩小后再保存')
    folder = _folder(d, key)
    entries = _entries(d, key)
    digest = hashlib.sha256(content.encode()).hexdigest()
    if entries and entries[0]['digest'] == digest:
        return
    item = {'id': uuid.uuid4().hex, 'created': time.time(), 'reason': reason, 'bytes': size,
            'digest': digest, 'content': content}
    atomic_text(folder / f"{item['id']}.json", json.dumps(item, ensure_ascii=False))
    for old in entries[KEEP - 1:]:
        (folder / f"{old['id']}.json").unlink(missing_ok=True)


def json_content(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def script_content(data: dict) -> str:
    return json_content({'title': data.get('META', {}).get('title', ''), 'pages': data.get('PAGES', [])})
