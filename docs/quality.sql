SELECT * FROM etl_audit ORDER BY source_table;
SELECT source_table, business_key, reason FROM etl_rejects ORDER BY source_table, business_key;
