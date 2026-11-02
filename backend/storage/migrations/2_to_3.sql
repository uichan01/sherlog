-- Add one immutable DATA dictionary snapshot per version. No existing row changes.
CREATE TABLE error_dictionary (
    dictionary_version TEXT NOT NULL,
    dictionary_json TEXT NOT NULL,
    CONSTRAINT pk_error_dictionary PRIMARY KEY (dictionary_version),
    CONSTRAINT ck_error_dictionary_contract CHECK (
        CASE WHEN json_valid(dictionary_json) THEN coalesce(
        json_type(dictionary_json) = 'object'
        AND json_type(dictionary_json, '$.name') = 'text'
        AND length(json_extract(dictionary_json, '$.name')) > 0
        AND json_type(dictionary_json, '$.version') = 'integer'
        AND json_extract(dictionary_json, '$.version') >= 1
        AND json_extract(dictionary_json, '$.status') IN ('draft', 'validated', 'approved')
        AND json_type(dictionary_json, '$.categories') = 'array'
        AND json_array_length(dictionary_json, '$.categories') > 0
        AND json_type(dictionary_json, '$.patterns') = 'array'
        AND dictionary_version = json_extract(dictionary_json, '$.name') || '-v' || json_extract(dictionary_json, '$.version'), 0)
        ELSE 0 END
    )
) STRICT;

CREATE TRIGGER error_dictionary_no_update BEFORE UPDATE ON error_dictionary
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
CREATE TRIGGER error_dictionary_no_delete BEFORE DELETE ON error_dictionary
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
CREATE TRIGGER error_dictionary_no_replace BEFORE INSERT ON error_dictionary
WHEN EXISTS (SELECT 1 FROM error_dictionary WHERE dictionary_version = NEW.dictionary_version)
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
