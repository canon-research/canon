// The app's pages and thinker tabs. Each feature adds its entries here; App.tsx and ThinkerPage.tsx render them.
import type { ComponentType } from 'react';
import type { ReaderTarget } from '../common';
import type { Filters, ThinkerStats, Universe } from '../types';
import Library from '../Library';
import SearchView from '../SearchView';
import Discover from '../Discover';
import Integrations from '../Integrations';
import ProjectsPage from './ProjectsPage';
import QueuePage from './QueuePage';
import ComparePage from './compare/ComparePage';
import EngagementTab from './engagement/EngagementTab';
import TimelineTab from './engagement/TimelineTab';
import SchoolsPage from './schools/SchoolsPage';
import ThinkerSchoolsTab from './schools/ThinkerSchoolsTab';
import TriagePage from './triage/TriagePage';
import CoverageTab from './triage/CoverageTab';
import HypothesesPage from './hypotheses/HypothesesPage';
import MemosPage from './memos/MemosPage';
import ThinkerMemos from './memos/ThinkerMemos';
import ConceptsPage from './semantic/ConceptsPage';
import IdeasTab from './semantic/IdeasTab';
import CohortsPage from './cohorts/CohortsPage';
import ClaimsPage from './claims/ClaimsPage';
import BundlesPage from './bundles/BundlesPage';
import SharingPage from './collab/SharingPage';
import ShareViewer from './collab/ShareViewer';
import JoinPage from './collab/JoinPage';
import ThinkerComments from './collab/ThinkerComments';

export interface PageProps { seg: string[]; query: URLSearchParams; openReader: (t: ReaderTarget) => void }
export type Section = 'corpus' | 'analysis' | 'writing' | 'workspace';
export interface RouteDef {
  path: string;            // first hash segment: #/<path>/...
  label: string;
  section?: Section;       // shown in the sidebar under this heading (omit to hide from the sidebar)
  hideInDemo?: boolean;    // pages that need a server (outside services, settings)
  component: ComponentType<PageProps>;
}

export const SECTIONS: [Section, string][] = [['corpus', 'Corpus'], ['analysis', 'Analysis'], ['writing', 'Writing'], ['workspace', 'Workspace']];

export const ROUTES: RouteDef[] = [
  { path: 'library', label: 'Library', section: 'corpus', component: () => <Library /> },
  { path: 'search', label: 'Search', section: 'corpus', component: ({ query, openReader }) => <SearchView initialQ={query.get('q') || ''} openReader={openReader} /> },
  { path: 'concepts', label: 'Concepts & semantic search', section: 'corpus', component: ConceptsPage },
  { path: 'discover', label: 'Discover', section: 'corpus', hideInDemo: true, component: ({ query }) => <Discover initialQ={query.get('q') || ''} /> },
  { path: 'compare', label: 'Compare thinkers', section: 'analysis', component: ComparePage },
  { path: 'schools', label: 'Schools', section: 'analysis', component: SchoolsPage },
  { path: 'triage', label: 'Secondary literature', section: 'analysis', component: ({ query }) => <TriagePage query={query} /> },
  { path: 'cohorts', label: 'Cohorts', section: 'analysis', component: CohortsPage },
  { path: 'hypotheses', label: 'Hypotheses', section: 'writing', component: HypothesesPage },
  { path: 'memos', label: 'Memos', section: 'writing', component: MemosPage },
  { path: 'claims', label: 'Re-read a claim', section: 'writing', component: ClaimsPage },
  { path: 'bundles', label: 'Reading bundles', section: 'writing', component: BundlesPage },
  { path: 'queue', label: 'Review queue', section: 'workspace', component: QueuePage },
  { path: 'projects', label: 'Projects', section: 'workspace', component: ProjectsPage },
  { path: 'sharing', label: 'Members & sharing', section: 'workspace', component: SharingPage },
  { path: 'integrations', label: 'Settings & integrations', section: 'workspace', hideInDemo: true, component: () => <Integrations /> },
  { path: 's', label: 'Shared view', component: ShareViewer },
  { path: 'join', label: 'Join a project', component: JoinPage },
];

export interface ThinkerTabProps {
  thinkerId: number;
  stats: ThinkerStats | null;
  universe: Universe | null;
  filters: Filters;
  openLedger: (personId: number) => void;
  openReader: (t: ReaderTarget) => void;
}
export interface ThinkerTabDef { key: string; label: string; component: ComponentType<ThinkerTabProps> }

/** Extra tabs on a thinker page, after Universe · People · Texts. */
export const THINKER_TABS: ThinkerTabDef[] = [
  { key: 'engagement', label: 'Engagement', component: EngagementTab },
  { key: 'timeline', label: 'Timeline', component: TimelineTab },
  { key: 'ideas', label: 'Ideas', component: IdeasTab },
  { key: 'schools', label: 'Schools', component: ThinkerSchoolsTab },
  { key: 'coverage', label: 'Coverage', component: CoverageTab },
  { key: 'memos', label: 'Memos', component: ThinkerMemos },
  { key: 'comments', label: 'Comments', component: ThinkerComments },
];
