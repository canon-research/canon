import { useState } from 'react';
import { ErrorNote, useDemo, type ReaderTarget } from '../../common';
import { useAction, useLoad } from '../ui';
import { schoolsApi, SchoolDetail, SuggestResult } from './api';
import { Dot, EngineLine, SuggestResultView } from './shared';
import MembersTab from './MembersTab';
import CitationsTab from './CitationsTab';
import GrowthTab from './GrowthTab';
import CompareTab from './CompareTab';
import TreeTab from './TreeTab';

const TABS: [string, string][] = [['members', 'Members'], ['citations', 'Citation analysis'], ['growth', 'Growth'], ['compare', 'Compare schools'], ['tree', 'Tree and details']];

export interface TabProps { school: SchoolDetail; reloadSchool: () => void; openReader: (t: ReaderTarget) => void }

export default function SchoolPage({ id, tab, openReader }: { id: number; tab: string; openReader: (t: ReaderTarget) => void }) {
  const demo = useDemo();
  const { data: school, err, reload } = useLoad(() => schoolsApi.detail(id), [id]);
  const { busy, err: aerr, run } = useAction();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState('');
  const rename = async () => {
    if (!school || !name.trim()) return;
    if (await run('rename', () => schoolsApi.patch(id, { name }))) { setEditing(false); reload(); }
  };
  const cur = TABS.some(([k]) => k === tab) ? tab : 'members';
  return (
    <div className="page wide">
      <div className="eyebrow"><a href="#/schools">Schools of thought</a> / school</div>
      <ErrorNote e={err || aerr} />
      {school && (
        <>
          <div className="sch-head">
            <Dot color={school.color} />
            {editing
              ? <><input value={name} onChange={(e) => setName(e.target.value)} style={{ fontSize: 20, width: 380 }} autoFocus onKeyDown={(e) => e.key === 'Enter' && rename()} />
                <button className="btn sm primary" disabled={!!busy} onClick={rename}>Save</button><button className="btn sm" onClick={() => setEditing(false)}>Cancel</button></>
              : <><h1>{school.name}</h1>{school.created_by === 'ai' && <span className="ai" title={school.source}>AI</span>}
                {!demo && <button className="link small" onClick={() => { setName(school.name); setEditing(true); }}>Rename</button>}</>}
          </div>
          <p className="sch-desc">{school.description || 'No description.'}</p>
          <p className="statsline">
            {school.member_count} direct members · {school.cone_count} people including sub-schools · {school.children.length} sub-schools
            {school.parents.length > 0 && <> · under {school.parents.map((p, i) => <span key={p.id}>{i > 0 && ' and '}<a href={`#/schools/${p.id}`}>{p.name}</a></span>)}</>}
            {school.source && <> · <span title="Where this school came from">source: {school.source}</span></>}
          </p>
          <div className="tabs">{TABS.map(([k, l]) => <a key={k} href={`#/schools/${id}/${k}`} className={cur === k ? 'active' : ''}>{l}</a>)}</div>
          {cur === 'members' && <MembersTab school={school} reloadSchool={reload} openReader={openReader} />}
          {cur === 'citations' && <CitationsTab school={school} reloadSchool={reload} openReader={openReader} />}
          {cur === 'growth' && <GrowthTab school={school} reloadSchool={reload} openReader={openReader} />}
          {cur === 'compare' && <CompareTab school={school} reloadSchool={reload} openReader={openReader} />}
          {cur === 'tree' && <TreeTab school={school} reloadSchool={reload} openReader={openReader} />}
        </>
      )}
    </div>
  );
}

/** "Suggest ..." button with the engine line and the result below it, shared by tabs. */
export function SuggestBox({ label, hint, call, after }: { label: string; hint: string; call: (useAi: boolean) => Promise<SuggestResult>; after?: () => void }) {
  const [useAi, setUseAi] = useState(true);
  const [res, setRes] = useState<SuggestResult | null>(null);
  const { busy, err, run } = useAction();
  return (
    <div>
      <div className="row-inline">
        <button className="btn" disabled={!!busy} onClick={async () => { const r = await run('s', () => call(useAi)); if (r) { setRes(r); after?.(); } }}>{busy ? 'Working…' : label}</button>
        <span className="muted">{hint}</span>
      </div>
      <EngineLine useAi={useAi} setUseAi={setUseAi} />
      <ErrorNote e={err} />
      {res && <SuggestResultView r={res} onClose={() => setRes(null)} />}
    </div>
  );
}
