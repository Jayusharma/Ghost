CREATE FUNCTION no_hard_delete() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'no hard delete: % on % is not allowed', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users', 'agents', 'vendors', 'mandates', 'payments']
    LOOP
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION no_hard_delete()',
            t || '_no_delete', t);
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE TRUNCATE ON %I
             FOR EACH STATEMENT EXECUTE FUNCTION no_hard_delete()',
            t || '_no_truncate', t);
    END LOOP;
END;
$$;