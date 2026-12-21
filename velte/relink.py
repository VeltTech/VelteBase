"""Points the file links an imported database stores at the project's own
storage.

An import copies rows exactly as they were, so a column that held the address
of a file in the cloud project still holds it after the files themselves have
been copied here. This finds every such value in the project's own tables (and
in the sign-in metadata, where avatars often live) and swaps the cloud storage
address for this project's, in one transaction."""

from psycopg import sql

from . import migration
from .backup import administrator
from .runtime import public_url

# Column types whose text holds a link as it is written. Character columns of a
# fixed width are left alone: a different length would not fit.
TYPES = ("text", "character varying", "json", "jsonb", "text[]", "character varying[]")
# Sign-in metadata, where an app often keeps a user's picture.
SIGN_IN = (("auth", "users", "raw_user_meta_data"), ("auth", "users", "raw_app_meta_data"))


def cloud(source):
    """The start of every storage address in the cloud project."""
    if not migration.PROJECT.fullmatch(source or ""):
        raise migration.ImportIssue("The cloud project reference is not valid.")
    return "https://" + source + ".supabase.co/storage/v1/"


def here(project):
    """The start of the same addresses in this project, at the address
    applications reach it by."""
    return public_url(project) + "/storage/v1/"


def columns(db):
    """Every column of the project's own tables that can hold a link, with the
    type to write the changed value back as."""
    schemas = list(migration.namespaces(db)) + ["auth"]
    rows = db.execute(
        """
        SELECT n.nspname, c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
               a.atttypid::regtype::text
        FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = ANY(%s) AND c.relkind = 'r'
          AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_depend d WHERE
            d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
        ORDER BY 1, 2, a.attnum
        """,
        (schemas,),
    ).fetchall()
    return [
        (schema, table, column, declared)
        for schema, table, column, declared, kind in rows
        if kind in TYPES and (schema != "auth" or (schema, table, column) in SIGN_IN)
    ]


def _place(schema, table, column):
    return sql.Identifier(schema, table), sql.Identifier(column)


def found(db, source):
    """How many rows of each column hold a link to the cloud project's files,
    and how many of those are signed links, which expire and are made again."""
    start = cloud(source)
    signed = start + "object/sign/"
    places = []
    for schema, table, column, _ in columns(db):
        name, col = _place(schema, table, column)
        rows, sign = db.execute(
            sql.SQL(
                "SELECT count(*), count(*) FILTER (WHERE strpos({c}::text, %s) > 0) "
                "FROM {t} WHERE strpos({c}::text, %s) > 0"
            ).format(t=name, c=col),
            (signed, start),
        ).fetchone()
        if rows:
            places.append(
                {"schema": schema, "table": table, "column": column, "rows": rows, "signed": sign}
            )
    return places


def report(project, config, source):
    """What would change, read without writing anything."""
    with administrator(project, config) as db:
        places = found(db, source)
        db.rollback()
    return {
        "source": source,
        "from": cloud(source),
        "to": here(project),
        "places": places,
        "rows": sum(p["rows"] for p in places),
    }


def apply(project, config, source):
    """Swap the cloud address for this project's in every value found, all in
    one transaction. Triggers and webhooks do not run for it: the rows are
    corrected, not changed by an app. Returns what was changed."""
    start, end = cloud(source), here(project)
    changed = []
    with administrator(project, config) as db:
        db.execute("SET LOCAL lock_timeout = '5s'")
        db.execute("SET LOCAL session_replication_role = replica")
        for schema, table, column, declared in columns(db):
            name, col = _place(schema, table, column)
            done = db.execute(
                sql.SQL(
                    "UPDATE {t} SET {c} = CAST(replace({c}::text, %s, %s) AS {k}) "
                    "WHERE strpos({c}::text, %s) > 0"
                ).format(t=name, c=col, k=sql.SQL(declared)),
                (start, end, start),
            ).rowcount
            if done:
                changed.append({"schema": schema, "table": table, "column": column, "rows": done})
        left = found(db, source)
        if left:
            db.rollback()
            raise migration.ImportIssue("Some links could not be changed. Nothing was written.")
        db.commit()
    return changed
