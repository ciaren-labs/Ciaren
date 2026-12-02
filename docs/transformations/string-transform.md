---
title: Clean Text with String Transform
search: string transform lower upper strip lstrip rstrip title capitalize len replace pad text
description: Clean Ciaren text columns with casing, trimming, replacement, padding or regex extraction. Configure a step and compare pandas and Polars exports.
---

# String transform: `stringTransform`

Apply a string operation to a column.

## Use cases

- Normalize casing (`lower`/`upper`/`title`/`capitalize`) and trim whitespace
  (`strip`, or one side only with `lstrip`/`rstrip`).
- Replace a substring, measure length (`len`), zero-pad codes (`pad`), or
  extract a capture group from a regular expression (`regex_extract`).

## What it does

Applies the chosen operation to every value in the target column of the output.
Chain multiple String transform nodes (one per operation) for multi-step cleaning.

<DataTransform
  transform="String transform: lower(email), then strip(name)"
  :before='{
    "columns":["name","email"],
    "rows":[["  Ada L ","ADA@EXAMPLE.COM"],["Grace H","GRACE@EXAMPLE.COM"]]
  }'
  :after='{
    "columns":["name","email"],
    "rows":[["Ada L","ada@example.com"],["Grace H","grace@example.com"]]
  }'
/>

## Configuration

| Config key | Type | Required | Description |
| --- | --- | --- | --- |
| `column` | string | Yes | Column to transform |
| `operation` | string | Yes | `lower`, `upper`, `strip`, `lstrip`, `rstrip`, `title`, `capitalize`, `len`, `replace`, `pad`, `regex_extract` |
| `find` | string | Conditional | Required for `replace` |
| `replace_with` | string | No | Replacement for `replace` (default empty) |
| `width` | int | Conditional | Target width, required for `pad` |
| `fill_char` | string | No | Pad character (default space) |
| `side` | string | No | `left` (default) or `right` for `pad` |
| `pattern` | string | Conditional | Required for `regex_extract`; must contain at least one capture group |
| `group` | int | No | Capture group to extract for `regex_extract` (default `1`; groups start at `1`) |

### Extract text with a regular expression

`regex_extract` replaces the selected column with the requested capture group.
Rows that do not match become null. For example, extract the numeric suffix from
values such as `ORD-1042`:

```json
{
  "column": "code",
  "operation": "regex_extract",
  "pattern": "([A-Z]+)-(\\d+)",
  "group": 2
}
```

Patterns must use syntax supported by both Python `re` and Polars' Rust regex
engine. Look-around assertions and backreferences are not supported. Use capture
groups to select the text to extract.

## Generated Python code

These exports trim whitespace from `region` (`operation: strip`), keeping empty strings and nulls. The illustration above applies different operations to `email` and `name`.

### pandas

```python
df_2 = df_1.assign(region=lambda _d: _d['region'].astype('string').str.strip())
```

### Polars

```python
df_2 = df_1.with_columns(pl.col('region').cast(pl.Utf8).str.strip_chars())
```

## Tips & common mistakes

- **`capitalize` vs `title`:** `capitalize` upper-cases only the first character
  of the whole string; `title` upper-cases the first letter of every word.
- **`replace` needs `find`; `pad` needs `width`; `regex_extract` needs a valid
  pattern with a capture group**: the form blocks saving otherwise.
- `len` produces an integer column (character counts), not text.

## See also

- [Replace values](./replace-values.md) · [Split column](./split-column.md)
