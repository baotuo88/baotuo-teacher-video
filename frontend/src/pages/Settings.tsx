import { useEffect, useRef, useState } from 'react';
import { Bot, Check, CircleAlert, CircleCheck, Cpu, Factory, Heart, Play, PlugZap, Search, Server, Volume2 } from 'lucide-react';
import { api, type Settings } from '../api';
import { Field, PageHeader, Panel, Seg, Spinner, Switch, toast } from '../ui';
import { useDraft } from '../drafts';
import ModelPicker from './ModelPicker';
import { playSample, VoicePicker } from './steps/Voice';

// Presets fill connection details; discover model IDs from the configured provider.
const PRESETS: { name: string; provider: 'anthropic' | 'openai'; base_url: string; model?: string; vision?: boolean }[] = [
  { name: 'Anthropic 官方', provider: 'anthropic', base_url: 'https://api.anthropic.com', vision: true },
  { name: 'OpenAI', provider: 'openai', base_url: 'https://api.openai.com/v1', vision: true },
  { name: 'DeepSeek', provider: 'openai', base_url: 'https://api.deepseek.com/v1', model: 'deepseek-chat', vision: false },
  { name: '阿里云百炼（通义）', provider: 'openai', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', vision: true },
  { name: 'Kimi（月之暗面）', provider: 'openai', base_url: 'https://api.moonshot.cn/v1', vision: false },
  { name: '智谱 GLM', provider: 'openai', base_url: 'https://open.bigmodel.cn/api/paas/v4', vision: true },
  { name: '硅基流动', provider: 'openai', base_url: 'https://api.siliconflow.cn/v1', vision: false },
  { name: 'OpenRouter', provider: 'openai', base_url: 'https://openrouter.ai/api/v1', vision: true },
];

interface System { engine: boolean; engine_ref: string; chrome: string; ffmpeg: string; docker: boolean; password: boolean }

const Yes = ({ children }: { children: React.ReactNode }) => <span className="ok-text"><CircleCheck />{children}</span>;
const No = ({ children, warn }: { children: React.ReactNode; warn?: boolean }) => <span className={warn ? 'warn-text' : 'err-text'}><CircleAlert />{children}</span>;

function safeSettings(s: Settings | null): Settings | null {
  if (!s) return null;
  const copy = structuredClone(s);
  copy.llm.api_key = ''; copy.tts.openai_api_key = '';
  return copy;
}
function isSettingsDraft(value: unknown): value is Settings {
  if (!value || typeof value !== 'object') return false;
  const s = value as Settings;
  const fields = (obj: unknown, keys: string[], type: string) => !!obj && typeof obj === 'object'
    && keys.every((key) => typeof (obj as Record<string, unknown>)[key] === type);
  return fields(s.llm, ['provider', 'base_url', 'api_key', 'auth', 'model', 'review_model'], 'string')
    && fields(s.llm, ['max_tokens', 'timeout'], 'number') && fields(s.llm, ['vision'], 'boolean')
    && (s.llm.temperature === null || typeof s.llm.temperature === 'number')
    && fields(s.tts, ['provider', 'voice', 'openai_base_url', 'openai_api_key', 'openai_model', 'openai_voice'], 'string')
    && fields(s.tts, ['speed', 'concurrency'], 'number')
    && fields(s.render, ['fps', 'workers'], 'number')
    && fields(s.pipeline, ['page_concurrency', 'check_concurrency', 'page_rounds'], 'number')
    && fields(s.pipeline, ['review'], 'boolean') && typeof s.preferences === 'string';
}

export default function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null);
  const current = useRef<Settings | null>(null);
  current.current = s;
  const [saved, setSaved] = useState('');
  const [saving, setSaving] = useState(false);
  const [picking, setPicking] = useState(false);
  const llmRevision = useRef(0);
  const [sys, setSys] = useState<System | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const [tested, setTested] = useState<Record<string, { ok: boolean; msg: string }>>({});
  useEffect(() => {
    let active = true;
    api.get<Settings>('/api/settings').then((x) => { if (active) { setS(x); setSaved(JSON.stringify(x)); } }).catch((e) => { if (active) toast.err(e); });
    api.get<System>('/api/system').then((x) => { if (active) setSys(x); }).catch(() => {});
    return () => { active = false; };
  }, []);
  const dirty = !!s && JSON.stringify(s) !== saved;
  const draftValue = safeSettings(s);
  const draftBase = saved ? JSON.stringify(safeSettings(JSON.parse(saved))) : '';
  const draft = useDraft<Settings | null>({ id: 'settings', leaveHint: 'API Key 不会暂存，未保存的密钥离开后需要重新输入。', value: draftValue, base: draftBase, dirty, ready: !!s,
    valid: isSettingsDraft, restore: (value) => {
      if (!value || !s) return;
      const next = safeSettings(value)!;
      // A saved key may only remain bound to the exact saved endpoint.
      const same = (a: string, b: string) => a.trim().replace(/\/+$/, '').toLowerCase() === b.trim().replace(/\/+$/, '').toLowerCase();
      const original: Settings = JSON.parse(saved);
      next.llm.api_key = same(next.llm.base_url, original.llm.base_url) ? original.llm.api_key : '';
      next.tts.openai_api_key = same(next.tts.openai_base_url, original.tts.openai_base_url) ? original.tts.openai_api_key : '';
      llmRevision.current++; setTested({}); setS(next);
      toast.ok('设置草稿已恢复；未保存的 API Key 需要重新填写');
    } });
  if (!s) return <div className="page narrow"><div className="row muted"><Spinner />加载中…</div></div>;
  const up = <K extends keyof Settings>(k: K, v: Partial<Settings[K]>) => {
    if (k === 'llm') { llmRevision.current++; setTested({}); }
    setS((cur) => cur && ({ ...cur, [k]: { ...(cur[k] as object), ...v } }));
  };
  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const x = await api.put<Settings>('/api/settings', s);
      // Preserve edits made while this save was in flight.
      if (current.current === s) draft.clear();
      setS((cur) => {
        if (cur === s) return x;
        if (!cur) return cur;
        return { ...cur,
          llm: { ...cur.llm, api_key: cur.llm.api_key === s.llm.api_key ? x.llm.api_key : cur.llm.api_key },
          tts: { ...cur.tts, openai_api_key: cur.tts.openai_api_key === s.tts.openai_api_key ? x.tts.openai_api_key : cur.tts.openai_api_key } };
      });
      setSaved(JSON.stringify(x));
      toast.ok('设置已保存');
    } catch (e) { toast.err(e); } finally { setSaving(false); }
  };
  const test = async (target: 'main' | 'review', vision = false) => {
    const key = vision ? 'vision' : target;
    const revision = llmRevision.current;
    setTesting(key);
    setTested((prev) => { const next = { ...prev }; delete next[key]; return next; });
    try {
      const r = await api.post<{ ok: boolean; model: string; reply: string; message: string }>('/api/settings/test-llm', { ...s.llm, target, vision_test: vision });
      if (revision === llmRevision.current) setTested((prev) => ({ ...prev, [key]: { ok: r.ok, msg: `${r.message}（${r.model}）：${r.reply.slice(0, 80)}` } }));
    } catch (e) {
      if (revision === llmRevision.current) setTested((prev) => ({ ...prev, [key]: { ok: false, msg: (e as Error).message } }));
    } finally { setTesting(null); }
  };
  const L = s.llm;

  return (
    <div className="page narrow stack">
      <PageHeader title="设置" desc="对所有视频生效的默认值。每部片的风格、配音还可以在项目里单独改。" sticky={dirty}
        actions={<>
          {dirty && <span className="small warn-text">有未保存的修改</span>}
          <button className="primary" disabled={!dirty || saving || draft.pending} onClick={save}>{saving ? <Spinner small /> : <Check />}{saving ? '保存中…' : '保存'}</button>
        </>} />

      {draft.notice}
      {dirty && <p className="small muted">草稿不保存 API Key；离开前请保存密钥。设置修改将在新任务中生效，正在运行的任务沿用启动时的参数。</p>}
      <fieldset className="editor-fieldset stack" disabled={draft.pending}>
      <Panel title="大模型" icon={<Bot />} sub="写分镜、口播、每页画面代码和看图审片都靠它。画面代码要求较高，推荐用强一些的模型。"
        foot={<>
          <div className="col" style={{ gap: 8, width: '100%' }}>
            <div className="row wrap gap-s">
              <button disabled={!!testing} onClick={() => test('main')}>{testing === 'main' ? <Spinner small /> : <PlugZap />}测试主模型</button>
              <button disabled={!!testing} onClick={() => test('review')}>{testing === 'review' ? <Spinner small /> : <PlugZap />}测试审片模型</button>
              <button disabled={!!testing} onClick={() => test('review', true)}>{testing === 'vision' ? <Spinner small /> : <Search />}测试审片看图</button>
            </div>
            <span className="small muted">使用当前填写的配置；审片模型留空时使用主模型。每次测试会调用模型，可能产生少量费用。看图结果仅代表本次样例。</span>
            {Object.entries(tested).map(([key, result]) => <span key={key} className={`small ${result.ok ? 'ok-text' : 'err-text'}`}>
              {key === 'main' ? '主模型' : key === 'review' ? '审片模型' : '审片看图'}：{result.msg}
            </span>)}
          </div>
        </>}>
        <div className="col" style={{ gap: 16 }}>
          <Field label="快速填入" as="div" hint="先选择接口并填写 Key，再获取模型列表，也可以手动填写模型名。">
            <div className="chips">
              {PRESETS.map((x) => (
                <button key={x.name} className={`chip small ${L.base_url === x.base_url ? 'on' : ''}`}
                  onClick={() => up('llm', { provider: x.provider, base_url: x.base_url, ...(x.model ? { model: x.model } : {}), vision: x.vision ?? L.vision })}>{x.name}</button>
              ))}
            </div>
          </Field>
          <Field label="接口格式" as="div">
            <Seg value={L.provider} onChange={(v) => up('llm', { provider: v })}
              options={[['anthropic', 'Anthropic Messages'], ['openai', 'OpenAI 兼容']]} />
          </Field>
          <div className="grid2">
            <Field label="接口地址"><input value={L.base_url} onChange={(e) => up('llm', { base_url: e.target.value })} /></Field>
            <Field label="API Key"><input type="password" autoComplete="off" value={L.api_key} placeholder="sk-…" onChange={(e) => up('llm', { api_key: e.target.value })} /></Field>
            <Field label="模型"><input value={L.model} onChange={(e) => up('llm', { model: e.target.value })} /></Field>
            <Field label="审片模型" optional hint="留空同上；可填一个便宜些的视觉模型。"><input value={L.review_model} onChange={(e) => up('llm', { review_model: e.target.value })} /></Field>
            {L.provider === 'anthropic' && (
              <Field label="鉴权方式">
                <select value={L.auth} onChange={(e) => up('llm', { auth: e.target.value })}>
                  <option value="x-api-key">x-api-key（官方）</option><option value="bearer">Authorization: Bearer（多数中转）</option>
                </select>
              </Field>
            )}
            <div className="grid2">
              <Field label="单次最长输出"><input type="number" min={128} max={262144} value={L.max_tokens} onChange={(e) => up('llm', { max_tokens: +e.target.value })} /></Field>
              <Field label="超时（秒）"><input type="number" min={5} max={3600} value={L.timeout} onChange={(e) => up('llm', { timeout: +e.target.value })} /></Field>
            </div>
          </div>
          <div className="model-tools">
            <button disabled={!L.base_url.trim() || !L.api_key.trim()} onClick={() => setPicking(true)}><Search />获取可用模型</button>
            <span className="small muted">读取当前配置，无需先保存；支持搜索并填入创作或审片模型。</span>
          </div>
          <Switch checked={L.vision} onChange={(v) => up('llm', { vision: v })} hint="开启后会看每页截图审片，并把截图一起发给它修改；纯文本模型请关掉。">模型能看图</Switch>
        </div>
      </Panel>

      <Panel title="配音" icon={<Volume2 />} sub="默认值，每部片可以单独改"
        foot={<>{s.tts.provider !== 'none' && <button onClick={() => playSample(s.tts)}><Play />试听</button>}</>}>
        <div className="col" style={{ gap: 16 }}>
          <VoicePicker value={s.tts} onChange={(v) => up('tts', v)} />
          {s.tts.provider === 'openai' && (
            <div className="grid3">
              <Field label="接口地址"><input value={s.tts.openai_base_url} onChange={(e) => up('tts', { openai_base_url: e.target.value })} /></Field>
              <Field label="API Key"><input type="password" autoComplete="off" value={s.tts.openai_api_key} onChange={(e) => up('tts', { openai_api_key: e.target.value })} /></Field>
              <Field label="模型"><input value={s.tts.openai_model} onChange={(e) => up('tts', { openai_model: e.target.value })} /></Field>
            </div>
          )}
          <Field label="同时合成几句" hint="Edge 朗读免费、不用 Key（走 api.msedgeservices.com）。硅基流动 CosyVoice：模型填 FunAudioLLM/CosyVoice2-0.5B，音色填 FunAudioLLM/CosyVoice2-0.5B:anna。">
            <input type="number" min={1} max={8} value={s.tts.concurrency} style={{ maxWidth: 160 }} onChange={(e) => up('tts', { concurrency: +e.target.value })} />
          </Field>
        </div>
      </Panel>

      <Panel title="制作" icon={<Factory />} sub="并行数按机器配置调：每个检查或渲染进程是一个 Chrome。">
        <div className="col" style={{ gap: 16 }}>
          <div className="grid3">
            <Field label="同时画几页"><input type="number" min={1} max={10} value={s.pipeline.page_concurrency} onChange={(e) => up('pipeline', { page_concurrency: +e.target.value })} /></Field>
            <Field label="同时检查几页"><input type="number" min={1} max={8} value={s.pipeline.check_concurrency} onChange={(e) => up('pipeline', { check_concurrency: +e.target.value })} /></Field>
            <Field label="每页最多检查几轮"><input type="number" min={1} max={6} value={s.pipeline.page_rounds} onChange={(e) => up('pipeline', { page_rounds: +e.target.value })} /></Field>
            <Field label="默认帧率" as="div"><Seg value={s.render.fps} onChange={(v) => up('render', { fps: v })} options={[[24, '24'], [30, '30'], [60, '60']]} /></Field>
            <Field label="默认渲染并行数"><input type="number" min={1} max={16} value={s.render.workers} onChange={(e) => up('render', { workers: +e.target.value })} /></Field>
          </div>
          <Switch checked={s.pipeline.review} onChange={(v) => up('pipeline', { review: v })} hint="需要模型能看图；关掉更快更省，只靠机器检查。">逐页看图审片</Switch>
        </div>
      </Panel>

      <Panel title="创作偏好" icon={<Heart />} sub="每部片都会遵守的要求，比如语气、配色习惯、结尾方式。">
        <textarea rows={4} value={s.preferences} placeholder="例：口播像朋友聊天，不说「众所周知」；结尾不要总结金句；数字尽量落在物体上" onChange={(e) => setS({ ...s, preferences: e.target.value })} />
      </Panel>

      {picking && <ModelPicker config={L} onClose={() => setPicking(false)} onSelect={(target, id) => up('llm', { [target]: id })} />}

      </fieldset>
      {sys && (
        <Panel title="运行环境" icon={<Server />}>
          <div className="kv">
            <span>渲染引擎</span><span>{sys.engine ? <Yes>已就位 {sys.engine_ref && <span className="mono muted">frametell@{sys.engine_ref}</span>}</Yes> : <No>没找到</No>}</span>
            <span>浏览器</span><span>{sys.chrome ? <span className="mono small">{sys.chrome}</span> : <No>没找到 Chrome / Chromium</No>}</span>
            <span>ffmpeg</span><span className="mono small">{sys.ffmpeg}</span>
            <span>访问密码</span><span>{sys.password ? <Yes>已开启</Yes> : <No warn>未设置（服务暴露在公网时请设置 APP_PASSWORD）</No>}</span>
            <span>运行方式</span><span className="row gap-s"><Cpu size={14} />{sys.docker ? 'Docker 容器' : '本机'}</span>
          </div>
        </Panel>
      )}
    </div>
  );
}
