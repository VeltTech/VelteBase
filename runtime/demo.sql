BEGIN;
CREATE TABLE IF NOT EXISTS public.pilot_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 150)
);
ALTER TABLE public.pilot_jobs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.pilot_jobs FROM PUBLIC, anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.pilot_jobs TO authenticated;
DROP POLICY IF EXISTS pilot_jobs_owner ON public.pilot_jobs;
CREATE POLICY pilot_jobs_owner ON public.pilot_jobs TO authenticated
USING (owner_id = (SELECT auth.uid())) WITH CHECK (owner_id = (SELECT auth.uid()));
-- The sample bucket takes files of up to 5 MB, so people who sign themselves
-- up to a public project cannot fill the computer's disk through it.
INSERT INTO storage.buckets(id, name, public, file_size_limit)
VALUES ('pilot-files','pilot-files',false,5242880)
ON CONFLICT (id) DO UPDATE SET public = false, file_size_limit = 5242880;
DROP POLICY IF EXISTS pilot_files_owner ON storage.objects;
CREATE POLICY pilot_files_owner ON storage.objects TO authenticated
USING (bucket_id = 'pilot-files' AND (storage.foldername(name))[1] = (SELECT auth.uid())::text)
WITH CHECK (bucket_id = 'pilot-files' AND (storage.foldername(name))[1] = (SELECT auth.uid())::text);
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_publication_tables WHERE pubname='supabase_realtime'
    AND schemaname='public' AND tablename='pilot_jobs') THEN
    ALTER PUBLICATION supabase_realtime ADD TABLE public.pilot_jobs;
  END IF;
END $$;
DROP POLICY IF EXISTS pilot_private_channels ON realtime.messages;
CREATE POLICY pilot_private_channels ON realtime.messages FOR SELECT TO authenticated
USING ((SELECT realtime.topic()) = 'pilot:' || (SELECT auth.uid())::text);
NOTIFY pgrst, 'reload schema';
COMMIT;
