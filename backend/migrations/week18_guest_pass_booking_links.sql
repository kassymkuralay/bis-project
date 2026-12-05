-- Week 18 additive Guest Pass booking links and private-table permissions.
-- Apply only after a reviewed backup and read-only preflight. This migration
-- preserves legacy passes: their new recipient/booking columns remain NULL.
-- It does not create, update, or delete any existing application records.

BEGIN;

DO $$
DECLARE
  required_column RECORD;
  target_name TEXT;
BEGIN
  IF current_user <> 'postgres' THEN
    RAISE EXCEPTION 'Week 18 stopped: run as the verified FastAPI database role postgres.';
  END IF;

  FOREACH target_name IN ARRAY ARRAY[
    'guest_passes', 'members', 'users', 'bookings', 'classes', 'trainers',
    'class_checkin_codes', 'class_attendance'
  ] LOOP
    IF to_regclass('public.' || target_name) IS NULL THEN
      RAISE EXCEPTION 'Week 18 stopped: required table public.% is missing.', target_name;
    END IF;
  END LOOP;

  FOR required_column IN
    SELECT * FROM (VALUES
      ('guest_passes', 'pass_id', 'integer'),
      ('guest_passes', 'member_id', 'integer'),
      ('guest_passes', 'code_hash', 'character varying'),
      ('guest_passes', 'expires_at', 'timestamp with time zone'),
      ('guest_passes', 'redeemed_at', 'timestamp with time zone'),
      ('guest_passes', 'redeemed_by_user_id', 'integer'),
      ('members', 'member_id', 'integer'),
      ('members', 'user_id', 'integer'),
      ('members', 'full_name', 'character varying'),
      ('users', 'user_id', 'integer'),
      ('bookings', 'booking_id', 'integer'),
      ('bookings', 'member_id', 'integer'),
      ('bookings', 'class_id', 'integer'),
      ('bookings', 'booking_status', 'character varying'),
      ('classes', 'class_id', 'integer'),
      ('classes', 'class_name', 'character varying'),
      ('classes', 'start_time', 'timestamp without time zone'),
      ('trainers', 'trainer_id', 'integer'),
      ('class_checkin_codes', 'class_id', 'integer'),
      ('class_checkin_codes', 'code', 'character varying'),
      ('class_attendance', 'booking_id', 'integer'),
      ('class_attendance', 'trainer_id', 'integer'),
      ('class_attendance', 'status', 'character varying')
    ) AS expected(table_name, column_name, data_type)
  LOOP
    IF NOT EXISTS (
      SELECT 1
      FROM information_schema.columns AS actual
      WHERE actual.table_schema = 'public'
        AND actual.table_name = required_column.table_name
        AND actual.column_name = required_column.column_name
        AND actual.data_type = required_column.data_type
    ) THEN
      RAISE EXCEPTION 'Week 18 stopped: expected public.%.% with type % was not found.',
        required_column.table_name, required_column.column_name, required_column.data_type;
    END IF;
  END LOOP;

  -- Confirm the referenced keys are actual single-column primary keys; this
  -- keeps an unexpected schema drift from being hidden by the later ALTER.
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS key_constraint
    JOIN pg_attribute AS key_column
      ON key_column.attrelid = key_constraint.conrelid
     AND key_column.attnum = key_constraint.conkey[1]
    WHERE key_constraint.contype = 'p'
      AND key_constraint.conrelid = 'public.guest_passes'::regclass
      AND cardinality(key_constraint.conkey) = 1
      AND key_column.attname = 'pass_id'
  ) OR NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS key_constraint
    JOIN pg_attribute AS key_column
      ON key_column.attrelid = key_constraint.conrelid
     AND key_column.attnum = key_constraint.conkey[1]
    WHERE key_constraint.contype = 'p'
      AND key_constraint.conrelid = 'public.members'::regclass
      AND cardinality(key_constraint.conkey) = 1
      AND key_column.attname = 'member_id'
  ) OR NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS key_constraint
    JOIN pg_attribute AS key_column
      ON key_column.attrelid = key_constraint.conrelid
     AND key_column.attnum = key_constraint.conkey[1]
    WHERE key_constraint.contype = 'p'
      AND key_constraint.conrelid = 'public.bookings'::regclass
      AND cardinality(key_constraint.conkey) = 1
      AND key_column.attname = 'booking_id'
  ) OR NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS key_constraint
    JOIN pg_attribute AS key_column
      ON key_column.attrelid = key_constraint.conrelid
     AND key_column.attnum = key_constraint.conkey[1]
    WHERE key_constraint.contype = 'p'
      AND key_constraint.conrelid = 'public.class_checkin_codes'::regclass
      AND cardinality(key_constraint.conkey) = 1
      AND key_column.attname = 'class_id'
  ) OR NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS key_constraint
    JOIN pg_attribute AS key_column
      ON key_column.attrelid = key_constraint.conrelid
     AND key_column.attnum = key_constraint.conkey[1]
    WHERE key_constraint.contype = 'p'
      AND key_constraint.conrelid = 'public.class_attendance'::regclass
      AND cardinality(key_constraint.conkey) = 1
      AND key_column.attname = 'booking_id'
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: the expected pass, member, or booking primary key is missing or incompatible.';
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS relation_constraint
    JOIN pg_attribute AS local_column
      ON local_column.attrelid = relation_constraint.conrelid
     AND local_column.attnum = relation_constraint.conkey[1]
    JOIN pg_attribute AS referenced_column
      ON referenced_column.attrelid = relation_constraint.confrelid
     AND referenced_column.attnum = relation_constraint.confkey[1]
    WHERE relation_constraint.contype = 'f'
      AND relation_constraint.conrelid = 'public.class_checkin_codes'::regclass
      AND relation_constraint.confrelid = 'public.classes'::regclass
      AND cardinality(relation_constraint.conkey) = 1
      AND local_column.attname = 'class_id'
      AND referenced_column.attname = 'class_id'
  ) OR NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS relation_constraint
    JOIN pg_attribute AS local_column
      ON local_column.attrelid = relation_constraint.conrelid
     AND local_column.attnum = relation_constraint.conkey[1]
    JOIN pg_attribute AS referenced_column
      ON referenced_column.attrelid = relation_constraint.confrelid
     AND referenced_column.attnum = relation_constraint.confkey[1]
    WHERE relation_constraint.contype = 'f'
      AND relation_constraint.conrelid = 'public.class_attendance'::regclass
      AND relation_constraint.confrelid = 'public.bookings'::regclass
      AND cardinality(relation_constraint.conkey) = 1
      AND local_column.attname = 'booking_id'
      AND referenced_column.attname = 'booking_id'
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: existing class check-in or attendance foreign keys do not match the expected schema.';
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'class_checkin_codes'
      AND column_name = 'code'
      AND data_type = 'character varying'
      AND character_maximum_length = 6
      AND is_nullable = 'NO'
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.class_checkin_codes'::regclass
      AND contype = 'c'
      AND conname = 'class_checkin_codes_code_length_check'
      AND pg_get_constraintdef(oid) LIKE '%^[0-9]{6}$%'
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: class check-in codes must be required six-digit numeric strings.';
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint AS relation_constraint
    JOIN pg_attribute AS local_column
      ON local_column.attrelid = relation_constraint.conrelid
     AND local_column.attnum = relation_constraint.conkey[1]
    JOIN pg_attribute AS referenced_column
      ON referenced_column.attrelid = relation_constraint.confrelid
     AND referenced_column.attnum = relation_constraint.confkey[1]
    WHERE relation_constraint.contype = 'f'
      AND relation_constraint.conrelid = 'public.class_attendance'::regclass
      AND relation_constraint.confrelid = 'public.trainers'::regclass
      AND cardinality(relation_constraint.conkey) = 1
      AND local_column.attname = 'trainer_id'
      AND referenced_column.attname = 'trainer_id'
  ) OR NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'class_attendance'
      AND column_name = 'trainer_id'
      AND data_type = 'integer'
      AND is_nullable = 'YES'
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: nullable trainer attendance snapshots are missing or incompatible.';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.class_attendance'::regclass
      AND contype = 'c'
      AND conname = 'class_attendance_status_check'
      AND pg_get_constraintdef(oid) LIKE '%not_checked_in%'
      AND pg_get_constraintdef(oid) LIKE '%attended%'
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.class_attendance'::regclass
      AND contype = 'c'
      AND conname = 'class_attendance_attempts_check'
      AND (
        pg_get_constraintdef(oid) ILIKE '%failed_attempts BETWEEN 0 AND 5%'
        OR (
          pg_get_constraintdef(oid) ILIKE '%failed_attempts >= 0%'
          AND pg_get_constraintdef(oid) ILIKE '%failed_attempts <= 5%'
        )
      )
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.class_attendance'::regclass
      AND contype = 'c'
      AND conname = 'class_attendance_checkin_time_check'
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: attendance status, lockout, or check-in timestamp constraints are missing or incompatible.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'guest_passes'
      AND column_name IN ('redeemed_by_member_id', 'booking_id')
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: one or more guest-pass link columns already exist; inspect before continuing.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE connamespace = 'public'::regnamespace
      AND conname IN (
        'guest_passes_redeemed_by_member_id_fkey',
        'guest_passes_booking_id_fkey',
        'guest_passes_redemption_link_pair_check',
        'guest_passes_not_self_redeemed_check',
        'guest_passes_booking_redeemed_check'
      )
  ) OR EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname IN ('guest_passes_recipient_redeemed_idx', 'guest_passes_booking_id_key')
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: a new constraint or index name already exists; inspect it before continuing.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename IN ('guest_passes', 'class_checkin_codes', 'class_attendance')
      AND policyname IN (
        'guest_passes_backend_only',
        'class_checkin_codes_backend_only',
        'class_attendance_backend_only'
      )
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: a Week 18 policy name already exists; inspect it before continuing.';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename IN ('guest_passes', 'class_checkin_codes', 'class_attendance')
      AND (
        'public' = ANY(roles)
        OR 'anon' = ANY(roles)
        OR 'authenticated' = ANY(roles)
      )
  ) THEN
    RAISE EXCEPTION 'Week 18 stopped: a broad client-facing policy exists on a protected table; review it without dropping existing policies.';
  END IF;

  IF NOT has_schema_privilege('postgres', 'public', 'USAGE')
     OR NOT (
       has_table_privilege('postgres', 'public.guest_passes', 'SELECT')
       AND has_table_privilege('postgres', 'public.guest_passes', 'INSERT')
       AND has_table_privilege('postgres', 'public.guest_passes', 'UPDATE')
       AND has_table_privilege('postgres', 'public.guest_passes', 'DELETE')
     )
     OR NOT (
       has_table_privilege('postgres', 'public.class_checkin_codes', 'SELECT')
       AND has_table_privilege('postgres', 'public.class_checkin_codes', 'INSERT')
       AND has_table_privilege('postgres', 'public.class_checkin_codes', 'UPDATE')
       AND has_table_privilege('postgres', 'public.class_checkin_codes', 'DELETE')
     )
     OR NOT (
       has_table_privilege('postgres', 'public.class_attendance', 'SELECT')
       AND has_table_privilege('postgres', 'public.class_attendance', 'INSERT')
       AND has_table_privilege('postgres', 'public.class_attendance', 'UPDATE')
       AND has_table_privilege('postgres', 'public.class_attendance', 'DELETE')
     ) THEN
    RAISE EXCEPTION 'Week 18 stopped: the FastAPI role postgres lacks required schema/table privileges.';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    RAISE EXCEPTION 'Week 18 stopped: expected Supabase roles anon and authenticated were not found.';
  END IF;
END $$;

ALTER TABLE public.guest_passes
  ADD COLUMN redeemed_by_member_id INTEGER,
  ADD COLUMN booking_id INTEGER;

ALTER TABLE public.guest_passes
  ADD CONSTRAINT guest_passes_redeemed_by_member_id_fkey
    FOREIGN KEY (redeemed_by_member_id) REFERENCES public.members(member_id) ON DELETE RESTRICT,
  ADD CONSTRAINT guest_passes_booking_id_fkey
    FOREIGN KEY (booking_id) REFERENCES public.bookings(booking_id) ON DELETE RESTRICT,
  ADD CONSTRAINT guest_passes_redemption_link_pair_check
    CHECK ((redeemed_by_member_id IS NULL) = (booking_id IS NULL)),
  ADD CONSTRAINT guest_passes_not_self_redeemed_check
    CHECK (redeemed_by_member_id IS NULL OR redeemed_by_member_id <> member_id),
  ADD CONSTRAINT guest_passes_booking_redeemed_check
    CHECK (booking_id IS NULL OR redeemed_at IS NOT NULL);

CREATE INDEX guest_passes_recipient_redeemed_idx
  ON public.guest_passes (redeemed_by_member_id, redeemed_at DESC)
  WHERE redeemed_by_member_id IS NOT NULL;
CREATE UNIQUE INDEX guest_passes_booking_id_key
  ON public.guest_passes (booking_id)
  WHERE booking_id IS NOT NULL;

-- The FastAPI service connects directly as postgres. Enable RLS as a second
-- boundary while explicitly allowing that server role. No client-facing role
-- receives table or sequence grants, and no broad client policy is created.
ALTER TABLE public.guest_passes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.class_checkin_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.class_attendance ENABLE ROW LEVEL SECURITY;

CREATE POLICY guest_passes_backend_only ON public.guest_passes
  FOR ALL TO postgres USING (true) WITH CHECK (true);
CREATE POLICY class_checkin_codes_backend_only ON public.class_checkin_codes
  FOR ALL TO postgres USING (true) WITH CHECK (true);
CREATE POLICY class_attendance_backend_only ON public.class_attendance
  FOR ALL TO postgres USING (true) WITH CHECK (true);

REVOKE ALL PRIVILEGES ON TABLE
  public.guest_passes, public.class_checkin_codes, public.class_attendance
  FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.guest_passes, public.class_checkin_codes, public.class_attendance
  TO postgres;

DO $$
DECLARE
  pass_sequence REGCLASS := pg_get_serial_sequence('public.guest_passes', 'pass_id')::regclass;
BEGIN
  IF pass_sequence IS NULL THEN
    RAISE EXCEPTION 'Week 18 stopped: guest_passes identity sequence was not found.';
  END IF;
  EXECUTE format('REVOKE ALL PRIVILEGES ON SEQUENCE %s FROM PUBLIC, anon, authenticated', pass_sequence);
  EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO postgres', pass_sequence);
END $$;

COMMIT;
