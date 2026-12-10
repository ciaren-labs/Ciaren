---
title: Database and Data Directory
description: "Where Ciaren stores its metadata and files: SQLite by default, PostgreSQL or MySQL with an async driver, migrations with ciaren db upgrade, and the data directory."
search: database postgres postgresql mysql sqlite aiosqlite asyncpg aiomysql data directory migrations db upgrade storage
---

# Database and Data Directory

Ciaren keeps its data in two places:

- the **database** holds metadata: flows, runs, schedules, connections, and
  dataset records;
- the **data directory** holds the files: uploads, run outputs, and previews.

![The Ciaren server stores metadata in a database and files in the data directory](/illustrations/guide/architecture.svg)

Back up both. A database without its data directory has records that point at
missing files.

## Choose a database

SQLite is the default and needs no setup. Ciaren uses **async SQLAlchemy**, so
the URL must name an async driver.

| Database | `CIAREN_DATABASE_URL` | Driver |
| --- | --- | --- |
| SQLite (default) | `sqlite+aiosqlite:///./ciaren.db` | bundled |
| PostgreSQL | `postgresql+asyncpg://user:pass@host:5432/dbname` | `pip install "ciaren[postgres]"` |
| MySQL or MariaDB | `mysql+aiomysql://user:pass@host:3306/dbname` | `pip install aiomysql` |

The `mysql` extra installs `pymysql` for the SQL Input and Output nodes. It does
not install the async driver for Ciaren's own database.

Set the URL in `.env`, in the environment, or with `ciaren serve --db-url`:

```bash
# .env
CIAREN_DATABASE_URL=postgresql+asyncpg://ciaren:secret@localhost:5432/ciaren
```

:::warning Async driver required
A plain `sqlite://`, `postgresql://`, or `mysql://` URL fails to connect. Use the
`+aiosqlite`, `+asyncpg`, or `+aiomysql` form.
:::

## Create and upgrade the schema

On startup, Ciaren creates any missing tables, so a new database needs no setup.
For a database you keep, run `ciaren db upgrade` before you start a new version.
It applies the Alembic migrations, and the startup path then leaves the schema to
them. Startup's additive column updates do not install missing constraints, so an
existing database without migration history is adopted only when its existing
tables, columns and constraints match the current models. If adoption is
refused, back up the database and migrate it from its actual schema revision
before retrying. Do not stamp an old schema as current: that skips the
migrations it still needs. The Docker image runs it on every start. See
[`ciaren db`](/guide/cli#ciaren-db) for the subcommands.

```bash
ciaren db upgrade
ciaren check      # confirms the driver is async and the database is reachable
```

## Data directory

`CIAREN_DATA_DIR` (default `.data`, relative to the directory you start Ciaren
from) is where uploaded files, run outputs, and previews are written. In
production, point it at a persistent, writable volume. `ciaren check` confirms
that it is writable.

By default, `file:` secret references may read the `secrets/` folder under it.
See [Connection secrets](/guide/connection-secrets).

## Next steps

- [Configuration Reference](/guide/configuration-reference): every variable
- [Production deployment](/guide/production-deployment): run it as a service
- [Docker](/guide/docker#data-persistence): where the volume is mounted
