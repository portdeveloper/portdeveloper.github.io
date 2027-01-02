---
title: "How blitz.devnads.com works"
description: "blitz.devnads.com started as sso-faucet in August 2025 and has since run 76 Monad Blitz hackathons across 40+ cities (2,072 projects, 1,391 builders). Here is how the faucet state machine, Postgres SKIP LOCKED email queue, Mux webhooks, and Mojo federation actually work."
slug: "how-blitz-devnads-com-works"
published_at: "2027-01-01T20:55:00Z"
modified_at: "2027-01-01T20:55:00Z"
date_display: "January 1, 2027"
section: "Developer tools"
tags:
  - Blitz
  - Postgres
  - Next.js
  - Monad
keywords:
  - blitz.devnads.com
  - Monad Blitz
  - hackathon platform
  - Postgres FOR UPDATE SKIP LOCKED
  - faucet idempotency
  - Mux webhooks
  - Neon Postgres
  - Drizzle ORM
cover:
  src: "assets/articles/how-blitz-devnads-com-works/cover.png"
  alt: "Cumulative public Monad Blitz events hosted on blitz.devnads.com from October 2025 through December 2026"
  og_alt: "Cumulative public Monad Blitz events hosted on blitz.devnads.com"
devto_id: 5434696
medium_url: "https://medium.com/@port_dev/how-blitz-devnads-com-works-cbd2d436c74a"
---

![Cumulative public Monad Blitz events hosted on blitz.devnads.com](assets/articles/how-blitz-devnads-com-works/cover.png "cumulative public Monad Blitz events hosted on blitz.devnads.com (plus private and domain-gated events, 76 total)")

[blitz.devnads.com](https://blitz.devnads.com/) is the web app used to run Monad Blitz hackathons. It started in August 2025 as a small testnet faucet (line 2 of `package.json` still says `"name": "sso-faucet"`) so people sitting in a hackathon room could sign in and claim testnet tokens instead of pasting wallet addresses into Telegram.

Since then it grew into the full event app: registration, teams, token claims, project submissions, pitch videos, voting, judging, email blasts and cross-platform event listings. As of January 2027 it has run 76 events across more than 40 cities (San Francisco, New York, London, Paris, Berlin, Amsterdam, Lisbon, Belgrade, Istanbul, Ankara, Seoul, Singapore, Kuala Lumpur, Jakarta, Bangalore, Mumbai, New Delhi, Lagos, Abuja, Sao Paulo, Buenos Aires, Mexico City, Medellin and others), with 1,391 unique participants, 2,072 submitted projects and 59,295 testnet tokens sent out.

The repo is private, so from the outside it just looks like an event directory. Inside it is a Next.js and TypeScript app on Vercel backed by Neon Postgres (28 tables, 43 SQL migrations, Drizzle ORM), Resend, Mux and 93 API routes. Most of that code is standard web app plumbing, so here are the four parts that actually got interesting once real rooms of people started hitting the site at the same time.

## Why hackathon traffic is annoying

Most web apps get traffic spread out over a day. A one-day hackathon sends almost all of its requests in synchronized bursts: everyone registers during check-in, everyone clicks Claim on the faucet at the same minute, teams upload pitch videos five minutes before the cutoff, and everyone votes at once. Meanwhile organizers are changing schedules live, switching who is presenting on the projector, or resetting stuck claims.

If there is a race condition anywhere, a room of 80 people will hit it pretty quickly.

## 1. The faucet: avoiding double-payouts on RPC timeouts

When 60 people claim testnet tokens in the same ten seconds, two things happen regularly: concurrent requests read the same account nonce and get rejected by the RPC (`nonce too low`, `already known`), or a request broadcasts a valid transaction and then times out waiting for a receipt while the transaction is still sitting in the mempool.

If you release the user's claim reservation whenever waiting for a receipt times out, the user clicks Claim again, the first transaction mines fifteen seconds later, and you paid them twice. If you never retry on RPC errors, people just get stuck.

So the payout logic (`src/lib/faucet-send.ts`) is pulled out behind two small interfaces (`FaucetChain` and `ReservationHooks`) with no DB or `viem` imports, which makes it easy to unit-test every timing bug with fakes. The rule is straightforward: only release a claim reservation if you can prove the payout did <em>not</em> happen and will not happen.

Each attempt does four things:

1. Calls `hold()` right before sending to refresh the reservation. If the row aged out and got swept while waiting, it bails without touching the chain.
2. Persists the transaction hash on the reservation (`recordHash(hash)`) <em>before</em> waiting for confirmation.
3. On a nonce error or retry with an existing `priorHash`, reads the confirmed nonce and re-checks `getReceiptStatus(priorHash)` <em>before</em> sending anything new. If the earlier transaction confirmed in the meantime, it just adopts that hash and returns success.
4. If the outcome is still unclear, throws `PayoutPendingError` and leaves the reservation locked so a later check can adopt it instead of sending a second payout.

## 2. Bulk email blasts from serverless functions

Once we had dozens of past events, organizers wanted to email previous attendees with open tracking and per-brand unsubscribes. Blitz runs on Vercel, where functions cap at 300 seconds (`maxDuration = 300`), and Resend's batch API takes 100 emails per call. If a run dies halfway through, you cannot drop the rest of the list and you cannot email the first half twice.

Instead of adding Redis or a separate worker box, the queue lives in Postgres (`src/lib/global-blast-drain.ts`). A cron hits the drain route with a 250-second budget so it always finishes before Vercel kills it, claiming 100 pending rows at a time:

```sql
UPDATE global_blast_recipients
SET status = 'sending', attempts = attempts + 1, claimed_at = now()
WHERE id IN (
  SELECT id FROM global_blast_recipients
  WHERE blast_id = $1 AND status = 'pending'
  ORDER BY id
  LIMIT 100
  FOR UPDATE SKIP LOCKED
)
RETURNING id, email
```

`FOR UPDATE SKIP LOCKED` means overlapping cron ticks never grab the same recipients. At the start of each run, rows stuck in `sending` for more than 10 minutes (from a crashed run) get reset to `pending`. If every single email in a 100-row chunk fails, the worker treats it as a Resend rate limit or outage rather than 100 bad addresses, puts the chunk back to `pending`, and stops so the next tick retries. If the 250-second budget runs out mid-blast, the next cron tick picks up where it left off.

## 3. Pitch videos, upload locks and shared webhooks

Teams upload pitch videos directly to Mux in chunks (`upchunk`), and Mux calls `/api/webhooks/mux` as assets move from `uploading` to `processing` to `ready`.

Two small edge cases came up here. First, Mux sends events for an environment to a single webhook URL, so preview deploys and local dev uploads fire `video.asset.ready` at production. If prod treats unknown asset IDs as orphans and deletes them, it deletes whoever is testing a preview branch. Now unknown asset IDs are logged and ignored (an orphan costs cents), and prod only deletes an asset when a known project row has already moved on to a newer `videoAssetId`.

Second, once presentation mode starts or voting opens, teams should not be able to swap the video or image queued for the projector. That lock (`src/lib/upload-lock.ts`) reads fresh event fields from Postgres rather than a cached copy, since an organizer may click Start ten seconds before a team tries a last-minute upload.

```ts
export function presentationLockReason(
  event: { presentationStartedAt: string | null; votingStartTime: string | null },
  nowMs: number,
  noun: "videos" | "project images"
): string | null {
  if (event.presentationStartedAt) {
    return `The presentation has started, so ${noun} are locked.`
  }
  if (event.votingStartTime && new Date(event.votingStartTime).getTime() <= nowMs) {
    return `Voting has opened, so ${noun} are locked.`
  }
  return null
}
```

Around that same schema sit Luma webhook sync, team invites, quadratic and capital voting, judge rubrics with private and shared notes, moderator claim resets with audit logs, and an admin endpoint that uses Claude to turn rough event text into a schedule.

## 4. Federating with Mojo

Monad has two separate hackathon apps with separate databases: Blitz and Mojo (`mojo.devnads.com`). To show Mojo events and projects on Blitz without merging codebases or sharing database credentials, Blitz pulls Mojo's API server-side (`src/lib/federation.ts`) under three rules:

1. Fail open on any error, timeout or bad JSON, returning an empty list so peer issues never break Blitz's homepage or `/showcase`.
2. Fetch light event summaries (`details=false`) on the homepage and only pull nested projects (`details=true`, cached 60s) on `/showcase`.
3. Treat all peer data as untrusted: validate fields, cap counts (50 events, 100 projects), allow only `http(s)` URLs, render peer Markdown as plain text only (no XSS), and strip participant emails so peer PII never reaches the browser.

## Keeping deploys safe

Schema changes go through 43 forward-only SQL migrations tracked in `public.applied_sql_migrations`, tested on throwaway Neon branches seeded with mock events (`pnpm seed`) before touching prod. Every PR runs unit tests and 19 real Playwright E2E specs (no mocks) against the Vercel preview deployment before merging. There is also `/api/health` and a `rollback.yml` workflow to flip prod back to the previous good deployment if something breaks during an event.

## What is still imperfect

A few obvious tradeoffs remain:

1. Rate limiting (`src/lib/rate-limit.ts`) uses an in-memory `Map`, so across multiple Vercel instances it is best-effort per instance rather than globally shared.
2. Keeping everything in one Next.js monolith on Vercel makes maintenance easy for one person, at the cost of designing background work around serverless time limits.
3. Federation polls Mojo with 60-second caching instead of push webhooks, so updates take up to a minute to show up.

Not bad for something whose `package.json` still thinks it is `sso-faucet`.

Questions?
