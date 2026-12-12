# Optional key and value validators for mappings

`deep_mapping` requires both a key validator and a value validator. A caller who only needs to verify that dictionary keys are nonempty strings currently has to supply a no-op value validator.

Allow a caller to supply just `key_validator` or just `value_validator`. Validate the corresponding part of each entry and require at least one validator. When both validators are supplied, check both parts as before.
