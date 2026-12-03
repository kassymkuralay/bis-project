-- Add an immutable trainer-at-session snapshot for attendance and reviews.
-- Existing attendance and reviews remain NULL; current class assignments are
-- not reliable evidence of who led historical sessions.
-- Apply manually only after reviewing the live schema and this migration.
BEGIN;

DO $$
DECLARE
  target_table TEXT;
  column_type TEXT;
  column_nullable TEXT;
  column_default TEXT;
  column_identity TEXT;
  column_generated TEXT;
  trainer_attnum SMALLINT;
  snapshot_attnum SMALLINT;
  fk_name TEXT;
  fk_named_matches BOOLEAN;
  fk_any_matches BOOLEAN;
  fk_same_columns BOOLEAN;
  index_name TEXT;
  index_exists BOOLEAN;
  index_valid BOOLEAN;
BEGIN
  IF to_regclass('public.class_attendance') IS NULL THEN
    RAISE EXCEPTION 'Required table public.class_attendance is missing.';
  END IF;
  IF to_regclass('public.class_reviews') IS NULL THEN
    RAISE EXCEPTION 'Required table public.class_reviews is missing.';
  END IF;
  IF to_regclass('public.trainers') IS NULL THEN
    RAISE EXCEPTION 'Required table public.trainers is missing.';
  END IF;

  -- The snapshot column must have the same integer type as the trainer PK.
  SELECT attnum INTO trainer_attnum
    FROM pg_attribute
   WHERE attrelid = 'public.trainers'::regclass
     AND attname = 'trainer_id'
     AND atttypid = 'integer'::regtype
     AND NOT attisdropped;
  IF trainer_attnum IS NULL OR NOT EXISTS (
    SELECT 1
      FROM pg_constraint
     WHERE conrelid = 'public.trainers'::regclass
       AND contype = 'p'
       AND convalidated
       AND conkey = ARRAY[trainer_attnum]::SMALLINT[]
  ) THEN
    RAISE EXCEPTION 'public.trainers.trainer_id must be the validated integer primary key.';
  END IF;

  -- Fail closed on incompatible existing columns. No default is allowed:
  -- old application versions must leave unknown historical snapshots NULL.
  FOREACH target_table IN ARRAY ARRAY['class_attendance', 'class_reviews'] LOOP
    SELECT data_type, is_nullable, column_default, is_identity, is_generated
      INTO column_type, column_nullable, column_default, column_identity, column_generated
      FROM information_schema.columns
     WHERE table_schema = 'public'
       AND table_name = target_table
       AND column_name = 'trainer_id';

    IF NOT FOUND THEN
      EXECUTE format('ALTER TABLE public.%I ADD COLUMN trainer_id INTEGER NULL', target_table);
    ELSIF column_type <> 'integer'
       OR column_nullable <> 'YES'
       OR column_default IS NOT NULL
       OR column_identity <> 'NO'
       OR column_generated <> 'NEVER' THEN
      RAISE EXCEPTION 'Existing public.%.trainer_id must be a nullable integer without a default, identity, or generated expression.', target_table;
    END IF;
  END LOOP;

  -- Add or validate the FK for each snapshot column. A conflicting FK or
  -- same-named object stops the transaction rather than being replaced.
  FOREACH target_table IN ARRAY ARRAY['class_attendance', 'class_reviews'] LOOP
    SELECT attnum INTO snapshot_attnum
      FROM pg_attribute
     WHERE attrelid = format('public.%I', target_table)::regclass
       AND attname = 'trainer_id'
       AND atttypid = 'integer'::regtype
       AND NOT attisdropped;
    IF snapshot_attnum IS NULL THEN
      RAISE EXCEPTION 'Could not verify public.%.trainer_id.', target_table;
    END IF;

    fk_name := target_table || '_trainer_id_fkey';
    SELECT EXISTS (
      SELECT 1 FROM pg_constraint AS c
       WHERE c.conrelid = format('public.%I', target_table)::regclass
         AND c.conname = fk_name
         AND c.contype = 'f'
         AND c.convalidated
         AND NOT c.condeferrable
         AND c.confrelid = 'public.trainers'::regclass
         AND c.confupdtype = 'a'
         AND c.confdeltype = 'n'
         AND c.conkey = ARRAY[snapshot_attnum]::SMALLINT[]
         AND c.confkey = ARRAY[trainer_attnum]::SMALLINT[]
    ) INTO fk_named_matches;

    IF EXISTS (
      SELECT 1 FROM pg_constraint AS c
       WHERE c.conrelid = format('public.%I', target_table)::regclass
         AND c.conname = fk_name
    ) AND NOT fk_named_matches THEN
      RAISE EXCEPTION 'Constraint % exists with an incompatible definition.', fk_name;
    END IF;

    SELECT EXISTS (
      SELECT 1 FROM pg_constraint AS c
       WHERE c.conrelid = format('public.%I', target_table)::regclass
         AND c.contype = 'f'
         AND c.convalidated
         AND NOT c.condeferrable
         AND c.confrelid = 'public.trainers'::regclass
         AND c.confupdtype = 'a'
         AND c.confdeltype = 'n'
         AND c.conkey = ARRAY[snapshot_attnum]::SMALLINT[]
         AND c.confkey = ARRAY[trainer_attnum]::SMALLINT[]
    ) INTO fk_any_matches;

    SELECT EXISTS (
      SELECT 1 FROM pg_constraint AS c
       WHERE c.conrelid = format('public.%I', target_table)::regclass
         AND c.contype = 'f'
         AND c.conkey = ARRAY[snapshot_attnum]::SMALLINT[]
    ) INTO fk_same_columns;

    IF NOT fk_any_matches AND fk_same_columns THEN
      RAISE EXCEPTION 'A conflicting foreign key already uses public.%.trainer_id.', target_table;
    ELSIF NOT fk_any_matches THEN
      EXECUTE format(
        'ALTER TABLE public.%I ADD CONSTRAINT %I FOREIGN KEY (trainer_id) REFERENCES public.trainers(trainer_id) ON DELETE SET NULL',
        target_table, fk_name
      );
    END IF;
  END LOOP;

  -- Validate or create non-unique partial indexes. They keep trainer deletion
  -- and rating aggregation bounded without indexing NULL historical snapshots.
  FOREACH target_table IN ARRAY ARRAY['class_attendance', 'class_reviews'] LOOP
    index_name := target_table || '_trainer_id_idx';
    SELECT EXISTS (
      SELECT 1 FROM pg_class AS idx
       WHERE idx.oid = to_regclass(format('public.%I', index_name))
    ) INTO index_exists;

    IF index_exists THEN
      SELECT i.indisvalid
         AND i.indisready
         AND NOT i.indisunique
         AND i.indnatts = 1
         AND i.indnkeyatts = 1
         AND am.amname = 'btree'
         AND i.indkey[0] = a.attnum
         AND regexp_replace(lower(pg_get_expr(i.indpred, i.indrelid)), '[[:space:]()]', '', 'g') = 'trainer_idisnotnull'
        INTO index_valid
        FROM pg_class AS idx
        JOIN pg_index AS i ON i.indexrelid = idx.oid
        JOIN pg_am AS am ON am.oid = idx.relam
        JOIN pg_attribute AS a
          ON a.attrelid = i.indrelid
         AND a.attname = 'trainer_id'
         AND NOT a.attisdropped
       WHERE idx.oid = to_regclass(format('public.%I', index_name))
         AND i.indrelid = format('public.%I', target_table)::regclass;
      IF index_valid IS DISTINCT FROM TRUE THEN
        RAISE EXCEPTION 'Index % exists with an incompatible definition.', index_name;
      END IF;
    ELSE
      EXECUTE format(
        'CREATE INDEX %I ON public.%I (trainer_id) WHERE trainer_id IS NOT NULL',
        index_name, target_table
      );
    END IF;
  END LOOP;
END;
$$;

COMMIT;
