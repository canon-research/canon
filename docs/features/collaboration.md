# Collaboration and access

Canon is a local, single-user tool by default: you open it and work, with no account and no sign-in. Everything on
this page is optional and stays off until you switch it on.

Code: `backend/canon/features/collab/`, `frontend/src/features/collab/`. Page: **Members & sharing** (`#/sharing`).

## Multi-user mode

Switch it on with `CANON_AUTH=1` in the environment, or from the Members & sharing page ("Enable multi-user mode",
which saves the same setting). The page creates the first user, the **administrator**, who owns every existing
project and sees their access token once. This works only while no users exist and only from the machine Canon runs
on (the peer address must be localhost, and a request that carries `X-Forwarded-For` is refused).

From then on every `/api` request needs `Authorization: Bearer <token>` (the frontend sends `canon.token` from
localStorage). Only the sha256 of a token is stored. Public exceptions: `/api/health`, `/api/meta`,
`/api/collab/status`, `/api/collab/me`, `/api/collab/join`, `/api/collab/bootstrap` and `GET /api/share/*`.

| role | may |
|---|---|
| viewer | read the project |
| editor | read and write (ingest, extraction, memos, queue, comments…) |
| owner | also manage members and invites, share links, sync, folder export, rename / archive / delete the project, Autopilot |
| admin | owner of every project; settings (`/api/integrations`), import, folder import, users |

Project routes are checked through `projects.set_access_checker`. Routes outside a project (ingest, extraction,
integration settings) are checked by a middleware: a signed-in user with the editor role somewhere, and an admin for
settings. Projects a user creates, duplicates or imports (admin only) become theirs. Projects you are not a member of
are hidden from the list. Switching back to single-user mode keeps accounts and memberships. The read-only demo
(`CANON_DEMO=1`) never asks for a token.

## Members and invites

Owners create single-use invitations with a role and an expiry. The raw invite token is shown once, as the link
`#/join?token=…`. Opening it asks for a name and creates the user (or, if already signed in, adds the project to the
existing account) and returns the user's access token once. A project always keeps at least one owner.

## Comments and suggestions

`<Comments entity="memo" id={…} suggest={{ field: 'body', original }} />` shows threads (one level of replies) with
resolve, reply, edit, delete. A comment may carry a suggestion `{field, original, proposed}`; accepting it writes
`proposed` into that field of the target, rejecting only marks it. If the text changed since the suggestion was made,
accepting answers 409 unless `force` is sent. Memos (`body`) and hypotheses (`statement`) are looked up lazily from
their features; if that feature is missing the answer is 400. Other features can allow suggestions with
`canon.features.collab.register_target(entity, getter, fields)`. Every thinker page has a Comments tab.

Comments on thinkers, persons and texts travel with project exports (by stable keys). Comments on memos and
hypotheses stay behind in exports, because their ids differ between installs.

## Share links

`<ShareButton kind="universe" title="…" getSnapshot={() => data} />` posts the JSON the page is showing and gets a
link `#/s/<token>`. The link shows that frozen snapshot read-only: persons become a bubble chart, arrays of objects
become tables. Scopes: `private` (project members), `link` (anyone with the link), `public` (also in the gallery,
`GET /api/share/gallery`). Links can expire or be revoked. `GET /api/share/<token>/html` (or the page's Share button,
"Download as HTML") gives one self-contained HTML file with its data and a small inline renderer, no network needed.

## Sync

Optional and whole-project: the project's data is exported and the other side's copy of *the same project* (matched by
a sync identity created on first use) is replaced; if it has none, the project is imported as new. Last sync wins.

* **Another Canon server**: add its address (and token, if it uses multi-user mode). Push posts the project to
  `/api/sync/receive`; pull fetches `/api/sync/export` and replaces the local project, keeping its id, name, members
  and share links. Requests go through `canon.integrations.http`, so offline mode is respected (503).
* **A folder**: export writes `<project>-<id>.canon-project.json` into any folder (for Dropbox or Syncthing); import
  reads every such file in a folder, replacing matching projects and importing the rest. In multi-user mode both are
  admin-only because they touch the server's disk.

## Activity

Comments, membership, invitations, sharing and sync are logged per project and listed on the page.

## API summary

`/api/collab/…`: `status`, `bootstrap`, `disable`, `me`, `me/token`, `users`, `members`, `invites`, `join`,
`activity`, `comments` (+ `accept`, `reject`), `shares`, `html`, `sync` (+ `push`, `pull`), `folder/export`,
`folder/import`. Public: `/api/share/gallery`, `/api/share/{token}`, `/api/share/{token}/html`. Between servers:
`/api/sync/receive`, `/api/sync/export`.
