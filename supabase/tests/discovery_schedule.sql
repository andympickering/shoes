do $$
declare
  job record;
  run_dates date[];
begin
  select schedule, command into strict job
  from cron.job
  where jobname = 'chnscraping-discovery-dispatch';

  if job.schedule <> '3 16 * * *'
    or position('date ''2026-12-07'') % 2 = 0' in job.command) = 0 then
    raise exception 'Unexpected discovery schedule or two-day filter';
  end if;

  select array_agg(day::date order by day) into run_dates
  from generate_series('2026-12-30'::date, '2027-01-04'::date, interval '1 day') as day
  where (day::date - date '2026-12-07') % 2 = 0;
  if run_dates <> array['2026-12-31'::date, '2027-01-02'::date, '2027-01-04'::date] then
    raise exception 'Unexpected two-day cadence: %', run_dates;
  end if;
end;
$$;
