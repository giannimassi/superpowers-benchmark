# Number field change events from step buttons

Set a `defaultValue` on `NumberField.Root` and pass an `onValueChange` handler. A click on the increment or decrement button changes the value once but calls the handler twice. A keyboard step already invokes the handler once.

Call `onValueChange` once with the updated value for each step-button click. Keep the single notification for a keyboard step.
