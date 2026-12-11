
CREATE FUNCTION check_payment_state_change() RETURNS trigger as $$
BEGIN 
    IF NEW.state = OLD.state THEN 
        RETURN NEW;
    END IF ;

    IF (OLD.state , NEW.state) IN (
        ('requested', 'reserved'),
        ('reserved',  'sent'),
        ('sent',      'posted'),
        ('sent',      'released'),
        ('sent',      'unknown'),
        ('unknown',   'posted'),
        ('unknown',   'released')

    ) THEN 
        RETURN NEW; 
    END IF;


    RAISE EXCEPTION 'illegal payment state change: % -> %', OLD.state, NEW.state;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER payments_state_machine
    BEFORE UPDATE ON payments
    FOR EACH ROW EXECUTE FUNCTION check_payment_state_change();