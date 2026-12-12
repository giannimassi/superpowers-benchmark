# Fractional variation axis locations

In `feaLib`, variable scalars can use user-space axis coordinates in feature definitions for variable kerning or mark positioning. Fractional axis locations are valid, but using them can cause a build to fail with a missing base master error.

Allow fractional coordinates in variable-scalar feature syntax and preserve their values when converting a scalar back to that syntax. Continue accepting integer coordinates.
