import { useEffect, useState } from 'react';
import { api } from './api';
import type { IntegrationsState, SettingView, SourceInfo, TestResult } from './types';
import { ErrorNote } from './common';

const STATUS_LABEL: Record<string, string> = { ready: 'ready', needs_key: 'needs key', disabled: 'disabled', offline: 'offline' };
const STATUS_CLS: Record<string, string> = { ready: 'green', needs_key: 'amber', disabled: '', offline: 'red' };
const CAP_LABEL: Record<string, string> = {
  search: 'search', doi: 'DOI lookup', citations: 'cited by', references: 'references', authors: 'people', author_works: 'author works',
  oa: 'open access', pdf_parse: 'PDF parsing', llm: 'language model', library: 'library',
};

const GROUPS: { id: string; title: string; blurb: string }[] = [
  { id: 'meta', title: 'Metadata & citations', blurb: 'Verify DOIs, follow citation links, identify people.' },
  { id: 'oa', title: 'Open access & catalogues', blurb: 'Find legal full-text copies and library records.' },
  { id: 'local', title: 'Local services', blurb: 'Run on your own machine; nothing leaves it.' },
  { id: 'refs', title: 'Reference managers', blurb: 'Exchange records with your own library.' },
];

export function groupOf(s: SourceInfo): string {
  const caps = s.capabilities;
  if (s.local) return 'local';
  if (caps.includes('library') || caps.includes('export') || s.name === 'zotero') return 'refs';
  if (caps.some((c) => ['citations', 'references', 'doi', 'authors'].includes(c))) return 'meta';
  return 'oa';
}

export function StatusPill({ status }: { status: string }) {
  return <span className={`pill ${STATUS_CLS[status] ?? ''}`}>{STATUS_LABEL[status] ?? status.replace(/_/g, ' ')}</span>;
}

function Field({ s, value, onChange, onClear }: { s: SettingView; value: string | undefined; onChange: (v: string) => void; onClear?: () => void }) {
  return (
    <label className="field">
      <span>{s.label}{s.from_env && <span className="muted"> · set in environment</span>}</span>
      {s.from_env ? (
        <input value={s.secret ? s.value : s.value || '(empty)'} readOnly disabled />
      ) : (
        <input
          type={s.secret ? 'password' : 'text'} autoComplete="off"
          value={value ?? (s.secret ? '' : s.value)}
          placeholder={s.secret ? (s.set ? s.value || '••••••' : 'not set') : ''}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      {s.help && <span className="help">{s.help}</span>}
      {s.secret && s.set && !s.from_env && onClear && <button type="button" className="link small" onClick={onClear}>clear saved value</button>}
    </label>
  );
}

function Switch({ on, onChange, label, disabled }: { on: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={label} disabled={disabled} className={'switch' + (on ? ' on' : '')} onClick={() => onChange(!on)}><i /></button>
  );
}

function ServiceCard({ s, onState }: { s: SourceInfo; onState: (st: IntegrationsState) => void }) {
  const [draft, setDraft] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState('');
  const [test, setTest] = useState<TestResult | { error: string } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const dirty = Object.keys(draft).length > 0;
  const enabled = s.status !== 'disabled';

  const save = async (values: Record<string, string | null>) => {
    setBusy('save'); setErr(null);
    try { onState(await api.saveSettings(values)); setDraft({}); } catch (e) { setErr(e); }
    setBusy('');
  };
  const runTest = async () => {
    setBusy('test'); setTest(null);
    try { setTest(await api.testSource(s.name)); } catch (e) { setTest({ error: e instanceof Error ? e.message : String(e) }); }
    setBusy('');
  };

  return (
    <div className={'panel svc' + (enabled ? '' : ' off')}>
      <div className="svc-head">
        <div className="svc-title">
          <span className="svc-name">{s.label || s.name}</span> <StatusPill status={s.status} />
          {s.homepage && <a className="link small" href={s.homepage} target="_blank" rel="noreferrer">website</a>}
        </div>
        <Switch on={enabled} disabled={!!busy} label={enabled ? `Disable ${s.label}` : `Enable ${s.label}`} onChange={(v) => save({ [`CANON_${s.name.toUpperCase()}_ENABLED`]: v ? '1' : '0' })} />
      </div>
      <p className="muted svc-desc">{s.description}</p>
      <div className="chiprow tight caps">{s.capabilities.map((c) => <span key={c} className="tag">{CAP_LABEL[c] ?? c.replace(/_/g, ' ')}</span>)}</div>
      {s.settings.length > 0 && (
        <div className="fields">
          {s.settings.map((st) => (
            <Field key={st.key} s={st} value={draft[st.key] ?? undefined}
              onChange={(v) => setDraft((d) => ({ ...d, [st.key]: v }))}
              onClear={() => save({ [st.key]: null })} />
          ))}
        </div>
      )}
      <div className="svc-foot">
        {s.settings.length > 0 && <button className="btn sm primary" disabled={!dirty || !!busy} onClick={() => save(Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== '' && v !== undefined)))}>{busy === 'save' ? 'Saving…' : 'Save'}</button>}
        <button className="btn sm" disabled={!!busy} onClick={runTest}>{busy === 'test' ? 'Testing…' : 'Test'}</button>
        {test && ('error' in test
          ? <span className="red-t small">{test.error}</span>
          : <span className={'small ' + (test.ok ? 'green-t' : 'red-t')}>{test.ok ? '✓ ' : '✕ '}{test.detail || (test.ok ? 'ok' : `not tested: ${STATUS_LABEL[test.status] ?? test.status}`)}</span>)}
      </div>
      <ErrorNote e={err} />
    </div>
  );
}

function GlobalPanel({ st, onState }: { st: IntegrationsState; onState: (s: IntegrationsState) => void }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState<unknown>(null);
  const save = async (values: Record<string, string | null>) => {
    setErr(null);
    try { onState(await api.saveSettings(values)); setDraft({}); } catch (e) { setErr(e); }
  };
  const offlineSetting = st.settings.find((x) => x.key === 'CANON_OFFLINE');
  const others = st.settings.filter((x) => x.key !== 'CANON_OFFLINE');
  return (
    <div className="panel">
      <h3>General</h3>
      <div className="fields grid">
        {others.map((s) => (
          <Field key={s.key} s={s} value={draft[s.key]} onChange={(v) => setDraft((d) => ({ ...d, [s.key]: v }))} />
        ))}
      </div>
      <div className="svc-foot">
        <label className="inline"><Switch on={st.offline} disabled={!!offlineSetting?.from_env} label="Offline mode" onChange={(v) => save({ CANON_OFFLINE: v ? '1' : '0' })} /> Offline mode{offlineSetting?.from_env && <span className="muted"> · set in environment</span>}</label>
        <span className="spacer" />
        <button className="btn sm primary" disabled={!Object.keys(draft).length} onClick={() => save(draft)}>Save</button>
        <button className="btn sm" onClick={async () => { try { const r = await api.clearCache(); setMsg(`Cleared ${r.deleted} cached response${r.deleted === 1 ? '' : 's'}.`); } catch (e) { setErr(e); } }}>Clear cache</button>
      </div>
      {msg && <p className="muted small">{msg}</p>}
      <ErrorNote e={err} />
    </div>
  );
}

export default function Integrations() {
  const [st, setSt] = useState<IntegrationsState | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api.integrations().then(setSt).catch(setErr); }, []);

  return (
    <div className="page">
      <div className="eyebrow">Integrations</div>
      <h1>Outside services</h1>
      <p className="statsline">Everything here is optional. Canon works fully offline; with these on, it can verify citations, follow citation links and find open-access copies. Settings in the environment always win over values saved here.</p>
      <ErrorNote e={err} />
      {!st && !err && <p className="muted">Loading…</p>}
      {st && (
        <>
          <GlobalPanel st={st} onState={setSt} />
          {GROUPS.map((g) => {
            const list = st.sources.filter((s) => groupOf(s) === g.id);
            if (!list.length) return null;
            return (
              <section key={g.id} className="group">
                <h3>{g.title} <span className="muted small">{g.blurb}</span></h3>
                <div className="svc-grid">{list.map((s) => <ServiceCard key={s.name} s={s} onState={setSt} />)}</div>
              </section>
            );
          })}
        </>
      )}
    </div>
  );
}
