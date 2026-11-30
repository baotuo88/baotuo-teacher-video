"""Task-local creation settings and prompt sources; credentials stay in memory only."""
from __future__ import annotations

import copy
import hashlib
from contextvars import ContextVar
from pathlib import Path

from . import config, settings

_active: ContextVar[dict | None] = ContextVar('task_config', default=None)


def capture() -> dict:
    sources = {}
    paths = list(config.PROMPTS_DIR.glob('*.md'))
    paths += list((config.ENGINE_DIR / 'lib').glob('*.js'))
    paths += list((config.ENGINE_DIR / 'styles').rglob('*.md'))
    paths += list((config.ENGINE_DIR / 'styles').rglob('*.js'))
    for path in sorted(set(paths)):
        sources[str(path)] = path.read_text('utf-8')
    return {'settings': settings.load(), 'sources': sources}


def current() -> dict:
    snapshot = _active.get()
    return copy.deepcopy(snapshot['settings']) if snapshot is not None else settings.load()


def read(path: Path) -> str:
    snapshot = _active.get()
    if snapshot is not None:
        # A new source added during a task must not silently change its prompts.
        if str(path) not in snapshot['sources']:
            raise FileNotFoundError(f'任务启动时不存在提示词文件：{path.name}')
        return snapshot['sources'][str(path)]
    return path.read_text('utf-8')


def public(snapshot: dict, options: dict | None = None) -> dict:
    cfg = copy.deepcopy(snapshot['settings'])
    for section, key in settings.SECRET_FIELDS:
        cfg[section].pop(key, None)
    # Record the prompt implementation as well as the frozen text sources.
    digest = hashlib.sha256()
    digest.update(Path(__file__).with_name('prompts.py').read_bytes())
    for path, source in sorted(snapshot['sources'].items()):
        digest.update(Path(path).name.encode())
        digest.update(source.encode())
    return {'settings': cfg, 'prompt_version': digest.hexdigest()[:16],
            'options': {k: v for k, v in (options or {}).items() if k in ('fps', 'workers', 'draft', 'subs', 'skip_approval', 'fix', 'determinism')}}


def exists(path: Path) -> bool:
    snapshot = _active.get()
    return str(path) in snapshot['sources'] if snapshot is not None else path.exists()


def files(directory: Path, pattern: str) -> list[Path]:
    snapshot = _active.get()
    if snapshot is None:
        return sorted(directory.glob(pattern))
    return sorted(Path(p) for p in snapshot['sources'] if Path(p).parent == directory and Path(p).match(pattern))
