\set ON_ERROR_STOP on
\pset pager off
SELECT version();
SELECT current_database(), current_user;
SHOW sql_compatibility;
SHOW log_min_messages;
BEGIN;
SET escape_string_warning=on;
SET client_min_messages=warning;
create table test1(a varchar(100) primary key, b varchar(100), c varchar(100), d varchar(100), e varchar(1000));
set standard_conforming_strings = off;
SHOW escape_string_warning;
SHOW standard_conforming_strings;
\echo INSERT-BEGIN
insert into test1 values('aa', 'aa', 'aa', 'aa', '{"defaultValue":"略略略\n略略略","i18nValue":{}}');
\echo INSERT-END
SELECT a, e=concat('{"defaultValue":"略略略',chr(10),'略略略","i18nValue":{}}') AS exact_value,
       length(e)-length(replace(e,chr(10),'')) AS lf_count,
       strpos(e,concat(chr(92),'n')) AS literal_pos FROM test1;
ROLLBACK;
