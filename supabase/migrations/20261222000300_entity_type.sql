-- Business type chosen by the owner, needed to know which documents are required. Additive.
ALTER TABLE public.applications ADD COLUMN IF NOT EXISTS entity_type text;
