ALTER TABLE audit_log
    ADD COLUMN leaf_index bigint NOT NULL UNIQUE CHECK (leaf_index >= 0);

CREATE TABLE audit_nodes (
    level integer NOT NULL CHECK (level >= 1),
    idx   bigint  NOT NULL CHECK (idx >= 0),
    hash  bytea   NOT NULL CHECK (length(hash) = 32),
    PRIMARY KEY (level, idx)
);

CREATE TRIGGER audit_nodes_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_nodes
    FOR EACH ROW EXECUTE FUNCTION ledger_append_only();

CREATE TRIGGER audit_nodes_no_truncate
    BEFORE TRUNCATE ON audit_nodes
    FOR EACH STATEMENT EXECUTE FUNCTION ledger_append_only();