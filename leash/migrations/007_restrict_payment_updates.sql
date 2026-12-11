CREATE OR REPLACE FUNCTION check_payment_state_change() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'state' - 'updated_at')
       IS DISTINCT FROM
       (to_jsonb(OLD) - 'state' - 'updated_at') THEN
        RAISE EXCEPTION 'payment % is frozen: only state may change', OLD.id;
    END IF;

    IF NEW.state = OLD.state THEN
        RETURN NEW;
    END IF;

    IF (OLD.state, NEW.state) NOT IN (
        ('requested', 'reserved'),
        ('reserved',  'sent'),
        ('sent',      'posted'),
        ('sent',      'released'),
        ('sent',      'unknown'),
        ('unknown',   'posted'),
        ('unknown',   'released')
    ) THEN
        RAISE EXCEPTION 'illegal payment state change: % -> %', OLD.state, NEW.state;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;