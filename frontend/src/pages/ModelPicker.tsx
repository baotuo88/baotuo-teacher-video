import { useEffect, useMemo, useRef, useState } from 'react';
import { Bot, Check, RefreshCw, Search } from 'lucide-react';
import { api, type Settings } from '../api';
import { Empty, Modal, Notice, Seg, Spinner } from '../ui';

type Model = { id: string; name: string; owned_by: string };
type Target = 'model' | 'review_model';

export default function ModelPicker({ config, onSelect, onClose }: {
  config: Settings['llm']; onSelect: (target: Target, id: string) => void; onClose: () => void;
}) {
  const [models, setModels] = useState<Model[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [target, setTarget] = useState<Target>('model');
  const [selected, setSelected] = useState(config.model);
  const generation = useRef(0);
  const load = async () => {
    const request = ++generation.current;
    setLoading(true);
    setError('');
    try {
      const result = await api.post<{ models: Model[] }>('/api/settings/models', {
        provider: config.provider, base_url: config.base_url, api_key: config.api_key, auth: config.auth,
      });
      if (request === generation.current) setModels(result.models);
    } catch (e) {
      if (request === generation.current) setError((e as Error).message);
    } finally {
      if (request === generation.current) setLoading(false);
    }
  };
  useEffect(() => {
    load();
    return () => { generation.current++; };
  }, [config.provider, config.base_url, config.api_key, config.auth]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return models.filter((m) => `${m.id} ${m.name} ${m.owned_by}`.toLowerCase().includes(q));
  }, [models, query]);
  const canApply = !loading && !error && models.some((m) => m.id === selected);

  return <Modal title="获取可用模型" icon={<Bot />} onClose={onClose} footer={<>
    <span className="small muted grow">选择后填入设置，点击页面「保存」才会生效。</span>
    <button onClick={onClose}>取消</button>
    <button className="primary" disabled={!canApply} onClick={() => { onSelect(target, selected); onClose(); }}>
      <Check />使用此模型
    </button>
  </>}>
    <div className="col" style={{ gap: 16 }}>
      <Notice>读取当前填写的接口和 Key，无需先保存。列表只代表接口公布的模型；能否生成内容、是否支持看图，还需测试或确认。</Notice>
      <div className="model-tools">
        <Seg value={target} onChange={(v) => { setTarget(v); setSelected(config[v]); }}
          options={[[ 'model', '用于创作' ], [ 'review_model', '用于审片' ]]} />
        <button disabled={loading} onClick={load}>{loading ? <Spinner small /> : <RefreshCw />}刷新列表</button>
      </div>
      <div className="search model-search"><Search /><input autoFocus aria-label="搜索模型"
        placeholder="搜索模型名称、ID 或提供方" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      <div role="status" aria-live="polite" className="small muted">
        {loading ? '正在读取模型列表…' : error ? '获取失败，可重试或返回手动填写。' : `共 ${models.length} 个模型，匹配 ${shown.length} 个`}
      </div>
      {error ? <div role="alert" className="model-feedback"><Notice kind="err">{error}</Notice></div> : loading ? (
        <div className="row"><Spinner />连接模型接口中…</div>
      ) : shown.length ? <div className="model-list" aria-label="模型列表">
        {shown.map((m) => <button key={m.id} className="model-option" aria-pressed={selected === m.id} onClick={() => setSelected(m.id)}>
          <span><b>{m.name || m.id}</b>{m.name !== m.id && <span className="mono small muted">{m.id}</span>}
            {m.owned_by && <span className="small muted">{m.owned_by}</span>}</span>
          {selected === m.id && <Check size={18} />}
        </button>)}
      </div> : <Empty icon={<Search />} title={models.length ? '没有匹配的模型' : '接口返回了空列表'}>
        {models.length ? '试试其他关键词，或清空搜索。' : '可以刷新重试，或返回设置页手动填写模型名。'}
      </Empty>}
      {selected && <div className="small model-feedback">已选：<span className="mono">{selected}</span></div>}
    </div>
  </Modal>;
}
