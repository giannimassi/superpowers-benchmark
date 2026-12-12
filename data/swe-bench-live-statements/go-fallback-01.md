# Log alerts for entries in the same second

Visible container log records can fail to match alert filters when multiple records share the same wall-clock second. For example, two matching records at `07:46:48.304` and `07:46:48.504` are ignored, while records a second apart work.

Include matching log records in alert processing even when multiple records occur within one second. Existing match behavior for entries in different seconds should still work.
