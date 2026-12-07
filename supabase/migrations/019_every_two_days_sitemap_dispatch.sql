do $migration$
declare
  discovery_job_id bigint;
begin
  if coalesce(current_setting('cron.timezone', true), 'GMT') not in
    ('UTC', 'GMT', 'Etc/UTC', 'Etc/GMT') then
    raise exception 'Set cron.timezone to UTC or GMT before scheduling discovery';
  end if;

  select jobid into strict discovery_job_id
  from cron.job
  where jobname = 'chnscraping-discovery-dispatch';

  perform cron.alter_job(
    discovery_job_id,
    schedule := '3 16 * * *',
    command := $command$
      select net.http_post(
        url := 'https://api.github.com/repos/andympickering/chnscraping/actions/workflows/discovery-scheduler.yml/dispatches',
        headers := jsonb_build_object(
          'Accept', 'application/vnd.github+json',
          'Content-Type', 'application/json',
          'Authorization', 'Bearer ' || (
            select decrypted_secret
            from vault.decrypted_secrets
            where name = 'github_actions_dispatch_token'
          ),
          'X-GitHub-Api-Version', '2022-11-28'
        ),
        body := '{"ref":"master"}'::jsonb,
        timeout_milliseconds := 10000
      )
      where ((now() at time zone 'UTC')::date - date '2026-12-07') % 2 = 0;
    $command$
  );
end;
$migration$;
