# Run-level model lifecycle hooks

A `RunHooks` object passed as `hooks` to `Runner.run(...)` does not receive its `on_llm_start` and `on_llm_end` callbacks. The equivalent `AgentHooks` callbacks already fire.

Call the run-level start callback just before each model call and the run-level end callback after the model returns. Pass the current run context and agent along with the prompt and input items for the start callback and the model response for the end callback. Existing agent-level callbacks should still work when run-level hooks are present.
