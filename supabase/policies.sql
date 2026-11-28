-- Deali uses Django as the only database client. The public SPA calls Django's API,
-- so browser roles must not query or mutate Django/Supabase tables directly.
DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'users',
        'stores',
        'products',
        'wishlist',
        'scrape_logs',
        'site_settings',
        'auth_group',
        'auth_group_permissions',
        'auth_permission',
        'django_admin_log',
        'django_content_type',
        'django_migrations',
        'django_session'
    ]
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'DROP POLICY IF EXISTS deali_deny_browser_access ON public.%I',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY deali_deny_browser_access ON public.%I '
            'FOR ALL TO anon, authenticated USING (false) WITH CHECK (false)',
            table_name
        );
    END LOOP;
END
$$;
