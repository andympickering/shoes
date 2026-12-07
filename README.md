# Project

Source code and supporting files for a software project.

People's Daily (`people`) and Beijing News (`bjnews`) are the only scheduled
sources. Their sitemap discoveries are followed by extraction of pending
sitemap records. Other discovery workflows and email alerts are disabled;
existing archive articles and alert subscriptions are retained. The archive
still uses authentication emails for invitations and password recovery.

Archive search uses a relevance ranking calculated at search
time, including for previously scraped articles. For each search term, the body
score is the number of occurrences per 1,000 story characters, with no match
cap. Stories shorter than 80 characters contribute no body score, but can
still match. Character counts include Chinese and non-Chinese text, punctuation,
and whitespace. Headline matches contribute 5 points each, up to 25 per term;
headline-only searches use that bonus without a story-length cutoff. The archive
displays scores to two decimal places while ranking uses unrounded scores.

To run either source's stages locally:

```bash
python -m scraper.sitemap_discovery --source people
python -m scraper.scrape_pending --source people
python -m scraper.sitemap_discovery --source bjnews
python -m scraper.scrape_pending --source bjnews
```

## Discovery scheduling

Supabase Cron evaluates the dispatch daily at 16:03 UTC and dispatches
`.github/workflows/discovery-scheduler.yml` every two days, anchored on
2026-12-07 UTC. This preserves a 48-hour cadence across month and year
boundaries. GitHub Actions still runs the discovery workflows and scrapers; only
the timer is hosted by Supabase. The scheduler dispatches each discovery unless
its workflow already has an active run.

Before applying `supabase/migrations/015_supabase_discovery_schedule.sql`:

1. Create a fine-grained GitHub token restricted to this repository with
   **Actions: write** permission.
2. Store it in Supabase Vault under the name
   `github_actions_dispatch_token`. Do not put the token in this repository or
   in the migration.
3. Store the same token (or another repository-scoped token with **Actions:
   write**) as the GitHub Actions repository secret `DISCOVERY_DISPATCH_TOKEN`.
   The scheduler uses this token to dispatch the discovery workflows so their
   completion can trigger article extraction. Without it, scheduling fails.
4. Apply `015_supabase_discovery_schedule.sql` to the Supabase project. It
   installs the extensions and schedules the daily HTTP dispatch to `master`.
5. Apply `016_reschedule_discovery_dispatch.sql` to set the existing job to
   12:47 UTC.
6. Apply `018_reschedule_discovery_dispatch.sql` and then
   `019_every_two_days_sitemap_dispatch.sql`.

If the 015 migration was already applied and the cron job is installed, apply
the remaining migrations in order; do not rerun 015.
Deploy the updated GitHub workflows and web app before applying migration 019.
Cancel any already-running obsolete workflows separately; repository changes
do not stop runs that are already in progress.

The migration requires Supabase's `pg_cron`, `pg_net`, and Vault extensions.
It also revokes `anon` and `authenticated` access to `pg_net`'s request and
response tables because queued request headers briefly contain the dispatch
token.
To confirm the job is installed, query `cron.job` for
`chnscraping-discovery-dispatch`. To inspect recent GitHub API responses, query
`net._http_response`; a successful workflow dispatch returns HTTP 204.
Confirm `show cron.timezone;` reports `GMT` or `UTC` so the run occurs at the
intended UTC time.
Rotate both stored copies before their GitHub token expires.

The workflow remains manually runnable through GitHub Actions' **Run workflow**
button.
