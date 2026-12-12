# Generate valid Faker mocks for nested arrays

Generate Faker mocks for an OpenAPI 3.1 response object whose `coordinates` property is an `anyOf` containing an array of integer arrays and a null alternative. The emitted mock contains invalid code in its nested `Array.from` calls.

Generate valid code for this schema. When the mock takes the array branch, it should produce a nested array of integers.
