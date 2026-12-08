CREATE TABLE users (
    id        UUID PRIMARY KEY DEFAULT gen_random_uuid()
    name      TEXT NOT NULL
    username  TEXT NOT NULL
    Role      TEXT NOT NULL DEFAULT 'AUDIT'  CHECK ( Role IN ('ADMIN' , 'AUDIT' , 'MANAGER'))
    password  BIGINT  -- NOT SURE ABOUT PASSWORD WHAT ITS STRING WHICH SHOULD BE MIN OF 8 LEN 
)

CREATE TABLE accounts (
    account_id       UUID PRIMARY KEY DEFAULT gen_random_uuid()
    balance          BIGINT NOT NULL DEFAULT 0 
    allow_negative   BOOLEAN NOT NULL DEFAULT false 
    -- WHY CHECK HERE 

)

CREATE TABLE agents (
   id        UUID PRIMARY KEY DEFAULT gen_random_uuid()
   -- NOT SURE ABOUT THE ID OF THE AGENTS DO WE STORE INSIDE THE DATABASE OR CREATE AND STORE IN KEY THAT IS THIS AGENT AUTHORISED OR WHAT 

)

CREATE TABLE vendors (
    id        UUID PRIMARY KEY DEFAULT gen_random_uuid()
    name      TEXT NOT NULL 
    status    TEXT NOT NULL DEFAULT 'NEW'  CHECK ( status IN ('NEW ', 'APPROVED' , 'PENDING'))
)

CREATE TABLE mandates (
    id        UUID PRIMARY KEY DEFAULT gen_random_uuid()
    body      TEXT NOT NULL 
    sign      BIGINT 
    version   INT 
    
)