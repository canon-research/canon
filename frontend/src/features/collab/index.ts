// Public surface of the collaboration feature, for other features to embed.
export { default as Comments } from './Comments';
export { default as ShareButton, shareUrl } from './ShareButton';
export { default as SignedInAs } from './SignedInAs';
export { default as SnapshotView } from './SnapshotView';
export { collabApi, downloadHtml } from './api';
export type { Role, ShareKind, Scope } from './api';
