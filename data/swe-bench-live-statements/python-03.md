# Invalid completion override warning

In IPython, set `IPCompleter.evaluation` to `limited` and `IPCompleter.policy_overrides` to `{'allowed_getattr_external': []}`. Then change `IPCompleter.evaluation` to `unsafe`, which does not support that override. Pressing Tab repeatedly now prints the same warning on each completion attempt.

Warn once for that invalid configuration. Prefer reporting the warning when the evaluation policy changes. Repeated completion attempts under the same configuration should stay quiet.
