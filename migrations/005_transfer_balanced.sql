CREATE FUNCTION check_transfer_balanced() RETURNS trigger AS $$
DECLARE 
debits  BIGINT;
credits BIGINT;
BEGIN 
  SELECT COALESCE(SUM(amount) FILTER (WHERE direction = 'debit') , 0),
         COALESCE(SUM(amount) FILTER (WHERE direction = 'credit') , 0)
    INTO debits, credits
    FROM ledger_entries
   WHERE transfer_id = NEW.transfer_id;
  
  IF debits <> credits THEN 
    RAISE EXCEPTION 'Transfer % Unbalanced: debits % credits % ', NEW.transfer_id , debits , credits;
 
  END IF;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;

     
CREATE CONSTRAINT TRIGGER ledger_entries_balanced
AFTER INSERT ON ledger_entries
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_transfer_balanced();