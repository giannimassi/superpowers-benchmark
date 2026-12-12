# Omit empty tables from extracted content

A page can contain an HTML table for a visual element such as a progress bar. Its cells contain no text, but extraction currently produces a Markdown table made entirely of empty cells.

Omit a table from extracted content when none of its cells contains text. Continue extracting tables that have text in at least one cell.
