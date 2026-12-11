CREATE FUNCTION log_payment_state_change() RETURNS trigger AS $$
BEGIN
    INSERT INTO payment_events (payment_id, from_state, to_state)
    VALUES (NEW.id, OLD.state, NEW.state);
    RETURN NULL;
END;
$$ LANGUAGE plpgsql; 


CREATE TRIGGER payment_events_only
    AFTER UPDATE ON payments
    FOR EACH ROW 
    WHEN (OLD.state IS DISTINCT FROM NEW.state)
    EXECUTE FUNCTION log_payment_state_change();