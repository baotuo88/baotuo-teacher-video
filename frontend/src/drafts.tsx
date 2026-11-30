import { useEffect, useRef, useState } from 'react';
import { useBlocker } from 'react-router-dom';
import { Modal, Notice } from './ui';

type RecordValue<T> = { version: 1; data: T; base: string; at: number };

// Callers pass only recoverable content. Settings explicitly strip both credential fields.
export function useDraft<T>({ id, value, base, dirty, ready = true, restore, valid, leaveHint = '' }: {
  id: string; value: T; base: string; dirty: boolean; ready?: boolean;
  leaveHint?: string; restore: (value: T) => void; valid: (value: unknown) => value is T;
}) {
  const key = `btv:draft:v1:${id}`;
  const [pending, setPending] = useState<RecordValue<T> | null>(null);
  const [loaded, setLoaded] = useState('');
  const [error, setError] = useState('');
  const [stored, setStored] = useState(false);
  const validator = useRef(valid);
  validator.current = valid;
  const encoded = JSON.stringify(value);
  const blocker = useBlocker(dirty);
  useEffect(() => {
    setPending(null); setStored(false); setError('');
    try {
      const text = localStorage.getItem(key);
      if (text) {
        const r = JSON.parse(text);
        if (r.version === 1 && typeof r.base === 'string' && typeof r.at === 'number' && validator.current(r.data)) setPending(r);
        else setError('旧草稿格式不兼容，无法恢复。');
      }
    } catch { setError('浏览器无法读取草稿，请及时保存到项目。'); }
    setLoaded(key);
  }, [key]);
  useEffect(() => {
    if (!ready || loaded !== key || pending) return;
    if (!dirty) {
      if (stored) {
        try { localStorage.removeItem(key); setStored(false); }
        catch { setError('无法清除已保存的草稿。'); }
      }
      return;
    }
    try {
      const text = JSON.stringify({ version: 1, data: JSON.parse(encoded), base, at: Date.now() });
      if (text.length > 2 * 1024 * 1024) throw new Error('too large');
      localStorage.setItem(key, text);
      setStored(true); setError('');
    } catch { setStored(false); setError('草稿未能保存在浏览器中（空间不足或内容过大），请及时保存。'); }
  }, [key, loaded, ready, dirty, encoded, base, pending, stored]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const clear = () => {
    try { localStorage.removeItem(key); setError(''); }
    catch { setError('无法删除浏览器草稿。'); }
    setPending(null); setStored(false);
  };
  const notice = <>
    {pending && ready && <Notice kind="warn">
      <div className="row wrap gap-s"><span className="grow">发现 {new Date(pending.at).toLocaleString()} 的未保存草稿。
        {pending.base !== base && '项目或设置已发生变化，恢复后请核对再保存。'}</span>
        <button className="small" onClick={() => { restore(pending.data); setPending(null); setStored(true); }}>恢复草稿</button>
        <button className="ghost small" onClick={() => { if (confirm('确定丢弃这份未保存的草稿？')) clear(); }}>丢弃草稿</button>
      </div>
    </Notice>}
    {dirty && !pending && <p className="small muted">{stored ? '未保存的内容已暂存于本浏览器，保存后才会应用。' : '有未保存的修改。'}</p>}
    {error && <Notice kind="warn">{error}</Notice>}
    {blocker.state === 'blocked' && <Modal title="离开编辑页面？" onClose={() => blocker.reset()} footer={<>
      <button onClick={() => blocker.reset()}>继续编辑</button>
      <button className="primary" onClick={() => blocker.proceed()}>离开页面</button>
    </>}>
      <p>还有修改没有保存。{stored ? '草稿已暂存于本浏览器，回来后可恢复。' : '未能确认最新修改已暂存，建议先保存。'}</p>
      {leaveHint && <p className="small warn-text">{leaveHint}</p>}
    </Modal>}
  </>;
  return { notice, clear, pending: !!pending };
}
