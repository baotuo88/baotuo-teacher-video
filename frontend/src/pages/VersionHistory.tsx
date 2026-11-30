import { useEffect, useRef, useState } from 'react';
import { History, RotateCcw } from 'lucide-react';
import { api, fmtDate, fmtSize, P } from '../api';
import { Code, Empty, Field, Modal, Notice, Spinner, toast } from '../ui';

type Kind = 'storyboard' | 'script' | 'page';
type Version = { id: string; created: number; reason: string; bytes: number };
type Listing = { versions: Version[]; current: string; current_error: string; limit: number };
const NAMES = { storyboard: '分镜', script: '口播', page: '画面代码' };
const IMPACT = {
  storyboard: '恢复后分镜需要重新确认。现有口播和画面保留，请按内容决定是否重写。',
  script: '恢复后请检查配音是否需要更新，并检查相关画面；成片需要重新渲染。',
  page: '恢复后请重新质检并生成缩略图；成片需要重新渲染。',
};

function HistoryDialog({ pid, kind, page, onClose, onRestored }: {
  pid: string; kind: Kind; page?: string; onClose: () => void; onRestored: () => void | Promise<void>;
}) {
  const base = `${P(pid)}/history/${kind}`;
  const query = page ? `?page=${encodeURIComponent(page)}` : '';
  const [listing, setListing] = useState<Listing | null>(null);
  const [selected, setSelected] = useState('');
  const [content, setContent] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const inFlight = useRef(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api.get<Listing>(`${base}${query}`).then((x) => {
      if (active) { setListing(x); setSelected(x.versions[0]?.id || ''); }
    }).catch((e) => { if (active) setError((e as Error).message); });
    return () => { active = false; };
  }, [base, query, retry]);
  useEffect(() => {
    let active = true;
    setContent(null); setConfirming(false);
    if (selected) api.get<{ content: string }>(`${base}/${selected}${query}`).then((x) => {
      if (active) setContent(x.content);
    }).catch((e) => { if (active) setError((e as Error).message); });
    return () => { active = false; };
  }, [base, query, selected, retry]);
  const restore = async () => {
    if (inFlight.current) return;
    inFlight.current = true; setRestoring(true); setError('');
    try {
      const result = await api.post<{ message: string }>(`${base}/${selected}/restore${query}`);
      toast.ok(result.message);
      onClose();
      await onRestored();
    } catch (e) { setError((e as Error).message); }
    finally { inFlight.current = false; setRestoring(false); }
  };
  return <Modal title={`${NAMES[kind]}版本记录${page ? ` · ${page}` : ''}`} icon={<History />} size="wide"
    busy={restoring} onClose={onClose} footer={<>
      <span className="small muted grow">每份内容保留最近 {listing?.limit || 20} 个不同版本，恢复前会保留当前内容。</span>
      <button disabled={restoring} onClick={confirming ? () => setConfirming(false) : onClose}>{confirming ? '返回对比' : '关闭'}</button>
      <button className="primary" disabled={restoring || content === null || content === listing?.current}
        onClick={confirming ? restore : () => setConfirming(true)}>{restoring ? <Spinner small /> : <RotateCcw />}
        {restoring ? '恢复中…' : confirming ? '确认恢复' : '恢复这个版本'}</button>
    </>}>
    <div className="col" style={{ gap: 16 }}>
      {error && <Notice kind="err"><span role="alert">{error}</span><button className="small" onClick={() => setRetry((n) => n + 1)}>重新加载</button></Notice>}
      {listing?.current_error && <Notice kind="warn">{listing.current_error}</Notice>}
      {confirming ? <Notice kind="warn">{IMPACT[kind]} 本次恢复会覆盖当前{NAMES[kind]}，当前内容可在版本记录中找回。</Notice> : <Notice>{IMPACT[kind]} 这里只恢复内容，不会自动开始生成或渲染。</Notice>}
      {!listing ? error ? <p className="muted">加载失败，请重试。</p> : <div className="row"><Spinner />加载版本记录…</div> : !listing.versions.length ?
        <Empty icon={<History />} title="还没有版本记录">从本次更新后的保存、生成或修改开始记录。旧项目首次被覆盖时，也会保留覆盖前的内容。</Empty> : <>
          <Field label="选择历史版本"><select value={selected} disabled={restoring || confirming} onChange={(e) => { setError(''); setSelected(e.target.value); }}>
            {listing.versions.map((v) => <option key={v.id} value={v.id}>{fmtDate(v.created)} · {v.reason} · {v.bytes < 1000 ? `${v.bytes} 字节` : fmtSize(v.bytes)}</option>)}
          </select></Field>
          <div className="grid2 version-compare">
            <div><h3>当前内容</h3><Code value={listing.current || '暂无内容'} readOnly lang={kind === 'page' ? 'js' : 'json'} height="42dvh" /></div>
            <div><h3>选中版本</h3>{content === null ? <Spinner /> : <Code value={content} readOnly lang={kind === 'page' ? 'js' : 'json'} height="42dvh" />}</div>
          </div>
          {content !== null && content === listing.current && <span className="small muted">这个版本与当前内容相同。</span>}
        </>}
    </div>
  </Modal>;
}

export default function VersionHistory({ pid, kind, page, disabled, onRestored }: {
  pid: string; kind: Kind; page?: string; disabled?: boolean; onRestored: () => void | Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  return <>
    <button className="ghost" disabled={disabled} title={disabled ? '请先结束制作、保存或取消当前编辑' : '查看并恢复历史版本'} onClick={() => setOpen(true)}><History />版本记录</button>
    {open && <HistoryDialog pid={pid} kind={kind} page={page} onClose={() => setOpen(false)} onRestored={onRestored} />}
  </>;
}
