import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CircleAlert, CircleCheck, Play, RefreshCw, ScanSearch } from 'lucide-react';
import { api, P } from '../api';
import { Modal, Notice, Spinner } from '../ui';

export type PreflightReport = { ok: boolean; checks: { id: string; label: string; status: 'ok' | 'warn' | 'error'; message: string }[] };
export type PendingStage = { path: string; body?: unknown; report?: PreflightReport };

export default function Preflight({ pid, pending, onClose, onStart }: {
  pid: string; pending: PendingStage; onClose: () => void; onStart: () => Promise<void>;
}) {
  const [report, setReport] = useState(pending.report);
  const [loading, setLoading] = useState(!pending.report);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (pending.report && retry === 0) return;
    let active = true;
    setLoading(true); setError('');
    api.post<PreflightReport>(`${P(pid)}/preflight`, { action: pending.path, options: pending.body || {} }).then((x) => {
      if (active) setReport(x);
    }).catch((e) => { if (active) setError((e as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [pid, pending, retry]);
  const start = async () => {
    setStarting(true); setError('');
    try { await onStart(); } catch (e) { setError((e as Error).message); }
    finally { setStarting(false); }
  };
  return <Modal title="制作前检查" icon={<ScanSearch />} busy={starting} onClose={onClose} footer={<>
    <span className="small muted grow">检查本地配置和环境，不发起模型调用。开始时后端会再次检查。</span>
    <button disabled={starting || loading} onClick={() => setRetry((n) => n + 1)}><RefreshCw />重新检查</button>
    <button className="primary" disabled={!report?.ok || loading || starting || !!error} onClick={start}>
      {starting ? <Spinner small /> : <Play />}{starting ? '启动中…' : '开始此步骤'}
    </button>
  </>}>
    <div className="col" style={{ gap: 16 }}>
      {error && <Notice kind="err"><span role="alert">{error}</span></Notice>}
      {loading ? <div className="row" role="status"><Spinner />检查中…</div> : report && <>
        <Notice kind={report.ok ? report.checks.some((x) => x.status === 'warn') ? 'warn' : 'ok' : 'err'}>
          {report.ok ? '必要条件已满足。请确认下方提示后开始制作。' : '有未满足的必要条件，请处理后重新检查。'}
        </Notice>
        <div className="preflight-list">
          {report.checks.map((c) => <div key={c.id} className="preflight-item">
            {c.status === 'ok' ? <CircleCheck className="ok-text" /> : <CircleAlert className={c.status === 'warn' ? 'warn-text' : 'err-text'} />}
            <div><b>{c.label}</b><div className="sub small">{c.message}</div></div>
          </div>)}
        </div>
        <Link className="btn" to="/settings" onClick={onClose}>前往设置</Link>
      </>}
    </div>
  </Modal>;
}
