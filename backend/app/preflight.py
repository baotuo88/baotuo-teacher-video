"""Free local checks before starting a production stage. No vendor requests or generation."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from fastapi import HTTPException

from . import config, film, settings, settings_schema, store

ACTIONS = {
    'storyboard/generate': 'storyboard', 'storyboard/revise': 'storyboard_revise', 'script/generate': 'script',
    'voice/generate': 'voice', 'pages/generate': 'pages', 'check': 'check', 'render': 'render', 'publish': 'publish', 'auto': 'auto',
}


def kind_for(action: str) -> str:
    if action in ACTIONS:
        return ACTIONS[action]
    parts = action.split('/')
    if len(parts) == 3 and parts[0] == 'pages' and parts[2] == 'redo':
        from .history import PAGE_ID
        if PAGE_ID.fullmatch(parts[1]):
            return 'page'
    raise HTTPException(400, '不支持的制作步骤')


def executable(name: str | None) -> bool:
    return bool(name and shutil.which(name))


def inspect(pid: str, kind: str, options: dict | None = None) -> dict:
    p, s = store.get(pid), settings.load()
    d = store.pdir(pid)
    options = options or {}
    checks = []

    def add(key: str, label: str, good: bool, success: str, failure: str, *, warning: bool = False):
        checks.append({'id': key, 'label': label, 'status': 'ok' if good else 'warn' if warning else 'error',
                       'message': success if good else failure})

    try:
        settings_schema.validate(s)
        add('settings', '制作参数', True, '配置类型和取值范围正确', '')
    except settings_schema.InvalidSettings as e:
        add('settings', '制作参数', False, '', str(e))
        return {'ok': False, 'checks': checks}

    sb = film.read_storyboard(d)
    script = bool(p.get('script_written') and (d / 'script.js').is_file())
    # Auto stops for storyboard approval: check only prerequisites of stages it can reach.
    auto_full = kind == 'auto' and bool(options.get('skip_approval') or (sb and p.get('storyboard_status') == 'approved'))
    needs_llm = kind in ('storyboard', 'storyboard_revise', 'script', 'pages', 'page', 'publish', 'auto') or (kind == 'check' and bool(options.get('fix')))
    needs_browser = kind in ('pages', 'page', 'check', 'render') or auto_full
    needs_voice = kind in ('voice', 'render') or auto_full
    if needs_llm:
        add('llm_key', '大模型 Key', bool(s['llm']['api_key'].strip()), '已配置 Key（本检查不验证账户权限）', '请到设置填写大模型 API Key')
        add('llm_model', '创作模型', bool(s['llm']['model'].strip()), f"当前模型：{s['llm']['model']}", '请到设置选择或填写创作模型')
    if kind in ('script', 'storyboard_revise'):
        add('storyboard', '分镜', bool(sb and sb.get('pages')), '已有分镜', '请先生成分镜')
    if kind in ('voice', 'pages', 'page', 'check', 'render', 'publish'):
        add('script', '口播', script, '已有口播', '请先生成或保存口播')
    if kind == 'auto' and not auto_full:
        add('approval', '分镜确认', False, '', '本次会停在分镜确认处；确认后可继续自动制作', warning=True)
    add('node', 'Node 运行环境', executable(config.NODE), '已找到 Node', '没有找到 Node，请检查安装和 NODE_BIN')
    add('engine', '渲染引擎', config.ENGINE_DIR.is_dir() and (config.ENGINE_DIR / 'node_modules').is_dir(),
        '引擎目录和依赖已就位', '引擎或依赖未安装，请先完成引擎安装')
    tools = set()
    if kind in ('storyboard', 'storyboard_revise') or (kind == 'auto' and not sb):
        tools.add('storyboard-lint.mjs')
    if kind not in ('storyboard', 'storyboard_revise'):
        tools.add('pages.mjs')
    if kind in ('script', 'voice') or auto_full:
        tools.add('script.mjs')
    if kind in ('pages', 'page') or auto_full or (kind == 'check' and options.get('fix')):
        tools.update(('check.mjs', 'snap.mjs'))
    if kind == 'check':
        tools.update(('lint.mjs', 'snap.mjs'))
    if kind == 'render' or auto_full:
        tools.add('render.mjs')
    if kind == 'publish':
        tools.add('publish.mjs')
    missing_tools = sorted(name for name in tools if not (config.ENGINE_DIR / 'tools' / name).is_file())
    add('tools', '制作工具', not missing_tools, '本步骤所需工具已就位', '引擎缺少工具：' + '、'.join(missing_tools))
    if needs_llm:
        required = []
        if kind in ('storyboard', 'storyboard_revise', 'script', 'auto'):
            required += ['PLANNER.md', 'LIB.md']
        if kind in ('pages', 'page') or auto_full or (kind == 'check' and options.get('fix')):
            required += ['PAGE.md', 'API.md', 'LIB.md']
            if s['pipeline']['review'] and s['llm']['vision']:
                required += ['REVIEW.md']
        missing = [name for name in required if not (config.PROMPTS_DIR / name).is_file()]
        add('prompts', '制作提示词', not missing, '所需提示词已就位', '缺少制作提示词：' + '、'.join(missing))
    if needs_browser:
        add('chrome', '画面检查 / 渲染浏览器', bool(config.CHROME and Path(config.CHROME).is_file() and os.access(config.CHROME, os.X_OK)),
            '已找到可执行的 Chrome / Chromium', '没有找到可执行的 Chrome / Chromium，请检查 CHROME_PATH')
        if kind in ('pages', 'page', 'auto'):
            add('vision', '看图审片', not s['pipeline']['review'] or s['llm']['vision'],
                '审片开关与视觉配置一致（视觉能力需自行测试）', '已开启审片，但「模型能看图」未开启，本次只执行机器检查', warning=True)
    if needs_voice:
        tts = film.tts_cfg(p)
        try:
            settings_schema.validate(s | {'tts': tts})
        except settings_schema.InvalidSettings as e:
            add('project_voice', '项目配音参数', False, '', str(e))
        if tts['provider'] == 'openai':
            add('tts_key', '配音 Key', bool(tts.get('openai_api_key')), '已配置配音 Key', '请到设置填写配音 API Key')
            add('tts_model', '配音模型和音色', bool(str(tts.get('openai_model', '')).strip() and str(tts.get('openai_voice', '')).strip()),
                '已配置配音模型和音色', '请填写配音模型和音色')
        elif tts['provider'] == 'edge':
            add('tts_voice', '配音音色', bool(tts.get('voice')), '已选择 Edge 音色（网络可用性在合成时验证）', '请选择配音音色')
        else:
            add('tts_none', '配音', True, '当前项目不配音', '')
    if kind == 'render' or auto_full or (needs_voice and film.tts_cfg(p)['provider'] != 'none'):
        add('ffmpeg', '音视频工具', executable(config.FFMPEG), '已找到 FFmpeg', '没有找到 FFmpeg，请检查安装和 FFMPEG_PATH')
    for key in ('skip_approval', 'draft', 'fix', 'determinism'):
        if key in options and not isinstance(options[key], bool):
            add(f'option_{key}', '本次制作参数', False, '', f'{key} 必须是布尔值')
    if kind == 'render':
        render_cfg = dict(s['render'])
        render_cfg.update({k: options[k] for k in ('fps', 'workers') if k in options})
        try:
            settings_schema.validate(s | {'render': render_cfg})
        except settings_schema.InvalidSettings as e:
            add('render_options', '本次渲染参数', False, '', str(e))
        for key in ('subs', 'draft'):
            if key in options and not isinstance(options[key], bool):
                add(key, '本次渲染参数', False, '', f'{key} 必须是布尔值')
    return {'ok': not any(c['status'] == 'error' for c in checks), 'checks': checks}


def ensure(pid: str, kind: str, options: dict | None = None) -> None:
    report = inspect(pid, kind, options)
    if not report['ok']:
        raise HTTPException(400, '制作前检查未通过：' + '；'.join(c['message'] for c in report['checks'] if c['status'] == 'error'))
