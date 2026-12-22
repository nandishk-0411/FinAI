-- Defence in depth: only the server touches these tables, so the browser roles keep no grants at all.
-- RLS with no policies already denies them. Applied to the preview project only.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
