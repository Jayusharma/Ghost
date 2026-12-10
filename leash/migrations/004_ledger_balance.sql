CREATE FUNCTION apply_entry_to_balance() RETURNS trigger AS $$
BEGIN
    UPDATE accounts
       SET balance_paise = balance_paise + NEW.amount_paise
     WHERE name = NEW.account_name;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER entries_update_balance
    AFTER INSERT ON entries
    FOR EACH ROW EXECUTE FUNCTION apply_entry_to_balance();