--- System Setup
SET application_name="container_setup";

CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

CREATE TABLE version
(
    table_name    VARCHAR(32)       NOT NULL,
    table_version INTEGER DEFAULT 0 NOT NULL,
    CONSTRAINT version_table_name_idx UNIQUE (table_name)
);

INSERT INTO version (table_name, table_version)
values ('version', '1');

CREATE TABLE trusted
(
    id           SERIAL PRIMARY KEY    NOT NULL,
    src_ip       VARCHAR(50)           NOT NULL,
    proto        VARCHAR(4)            NOT NULL,
    from_pattern VARCHAR(64) DEFAULT NULL,
    ruri_pattern VARCHAR(64) DEFAULT NULL,
    tag          VARCHAR(64),
    priority     INTEGER     DEFAULT 0 NOT NULL
);

CREATE INDEX trusted_peer_idx ON trusted (src_ip);

INSERT INTO version (table_name, table_version)
values ('trusted', '6');

CREATE TABLE address
(
    id      SERIAL PRIMARY KEY  NOT NULL,
    grp     INTEGER  DEFAULT 1  NOT NULL,
    ip_addr VARCHAR(50)         NOT NULL,
    mask    INTEGER  DEFAULT 32 NOT NULL,
    port    SMALLINT DEFAULT 0  NOT NULL,
    tag     VARCHAR(64)
);

INSERT INTO version (table_name, table_version)
values ('address', '6');

CREATE TABLE location
(
    id            SERIAL PRIMARY KEY                     NOT NULL,
    ruid          VARCHAR(64)  DEFAULT ''                NOT NULL,
    username      VARCHAR(64)  DEFAULT ''                NOT NULL,
    domain        VARCHAR(64)  DEFAULT NULL,
    contact       VARCHAR(255) DEFAULT ''                NOT NULL,
    received      VARCHAR(128) DEFAULT NULL,
    path          VARCHAR(512) DEFAULT NULL,
    expires       TIMESTAMP WITHOUT TIME ZONE DEFAULT '2030-05-28 21:32:15' NOT NULL,
    q             REAL         DEFAULT 1.0               NOT NULL,
    callid        VARCHAR(255) DEFAULT 'Default-Call-ID' NOT NULL,
    cseq          INTEGER      DEFAULT 1                 NOT NULL,
    last_modified TIMESTAMP WITHOUT TIME ZONE DEFAULT '1900-01-01 00:00:01' NOT NULL,
    flags         INTEGER      DEFAULT 0                 NOT NULL,
    cflags        INTEGER      DEFAULT 0                 NOT NULL,
    user_agent    VARCHAR(255) DEFAULT ''                NOT NULL,
    socket        VARCHAR(64)  DEFAULT NULL,
    methods       INTEGER      DEFAULT NULL,
    instance      VARCHAR(255) DEFAULT NULL,
    reg_id        INTEGER      DEFAULT 0                 NOT NULL,
    server_id     INTEGER      DEFAULT 0                 NOT NULL,
    connection_id INTEGER      DEFAULT 0                 NOT NULL,
    keepalive     INTEGER      DEFAULT 0                 NOT NULL,
    partition     INTEGER      DEFAULT 0                 NOT NULL,
    CONSTRAINT location_ruid_idx UNIQUE (ruid)
);

CREATE INDEX location_account_contact_idx ON location (username, domain, contact);
CREATE INDEX location_expires_idx ON location (expires);
CREATE INDEX location_connection_idx ON location (server_id, connection_id);

INSERT INTO version (table_name, table_version)
values ('location', '9');

CREATE TABLE location_attrs
(
    id            SERIAL PRIMARY KEY      NOT NULL,
    ruid          VARCHAR(64)  DEFAULT '' NOT NULL,
    username      VARCHAR(64)  DEFAULT '' NOT NULL,
    domain        VARCHAR(64)  DEFAULT NULL,
    aname         VARCHAR(64)  DEFAULT '' NOT NULL,
    atype         INTEGER      DEFAULT 0  NOT NULL,
    avalue        VARCHAR(255) DEFAULT '' NOT NULL,
    last_modified TIMESTAMP WITHOUT TIME ZONE DEFAULT '1900-01-01 00:00:01' NOT NULL
);

CREATE INDEX location_attrs_account_record_idx ON location_attrs (username, domain, ruid);
CREATE INDEX location_attrs_last_modified_idx ON location_attrs (last_modified);

INSERT INTO version (table_name, table_version)
values ('location_attrs', '1');

CREATE TABLE domain
(
    id            SERIAL PRIMARY KEY NOT NULL,
    domain        VARCHAR(64)        NOT NULL,
    did           VARCHAR(64) DEFAULT NULL,
    last_modified TIMESTAMP WITHOUT TIME ZONE DEFAULT '1900-01-01 00:00:01' NOT NULL,
    CONSTRAINT domain_domain_idx UNIQUE (domain)
);

INSERT INTO version (table_name, table_version)
values ('domain', '2');

CREATE TABLE domain_attrs
(
    id            SERIAL PRIMARY KEY NOT NULL,
    did           VARCHAR(64)        NOT NULL,
    name          VARCHAR(32)        NOT NULL,
    type          INTEGER            NOT NULL,
    value         VARCHAR(255)       NOT NULL,
    last_modified TIMESTAMP WITHOUT TIME ZONE DEFAULT '1900-01-01 00:00:01' NOT NULL,
    CONSTRAINT domain_attrs_domain_attrs_idx UNIQUE (did, name, value)
);

INSERT INTO version (table_name, table_version)
values ('domain_attrs', '1');


INSERT INTO domain (domain, did)
values ('{{ DOMAIN }}', '{{ DOMAIN }}');
