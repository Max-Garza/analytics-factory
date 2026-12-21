# Standard: SQL modeling (made-up example)

Applies to every dbt model.

## Layers

1. A staging model reads one source table and only renames and types it. It does not join.
2. Staging and intermediate models are views. Marts are tables.

## Documentation and ownership

3. Every model has a description, a group and a primary domain.
4. Every mart column is described.

## Tests

5. Every mart has a test that its key is unique.

## Dates

6. No model reads the clock. The end of the data comes from the calendar dimension.
