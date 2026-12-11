CREATE FUNCTION check_mandate_change() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'status') IS DISTINCT FROM (to_jsonb(OLD) - 'status') THEN
        RAISE EXCEPTION 'mandate % is frozen: only status may change', OLD.id;
    END IF;

    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;

    IF (OLD.status, NEW.status) NOT IN (
        ('ACTIVE', 'RETIRED'),
        ('ACTIVE', 'REVOKED')
    ) THEN
        RAISE EXCEPTION 'illegal mandate status change: % -> %', OLD.status, NEW.status;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER mandates_frozen
    BEFORE UPDATE ON mandates
    FOR EACH ROW EXECUTE FUNCTION check_mandate_change();