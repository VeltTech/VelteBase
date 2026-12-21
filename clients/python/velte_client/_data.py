"""Tables and database functions, through the project's Data API."""

import json

from ._http import VelteError, record


class Response:
    """What a query answered: ``data`` is the rows (or one row after
    ``single()``), ``count`` the number of matching rows when it was asked
    for."""

    def __init__(self, data, count=None):
        self.data = data
        self.count = count

    def __repr__(self):
        return "Response(data=%r, count=%r)" % (self.data, self.count)


def literal(value):
    """A value as the Data API reads it in a filter."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def listed(value):
    """A value inside a list in a filter: quoted when it holds a character
    the list syntax uses."""
    text = literal(value)
    if any(mark in text for mark in ',.:()"\\ ') or text == "":
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


class Query:
    """One request being put together. Every step returns the query, so
    steps chain; ``execute()`` sends it."""

    def __init__(self, http, path, schema=None, method="GET", body=None):
        self._http = http
        self._path = path
        self._schema = schema
        self._method = method
        self._body = body
        self._filters = []
        self._params = {}
        self._prefer = []
        self._headers = {}
        self._one = None

    # What to do ---------------------------------------------------------

    def select(self, columns="*", *, count=None):
        """Read rows, or name the columns to get back after a change.
        ``count="exact"`` also counts every matching row."""
        self._params["select"] = "".join(str(columns).split())
        if count:
            self._prefer.append("count=" + count)
        if self._method != "GET" and "return=representation" not in self._prefer:
            self._prefer.append("return=representation")
        return self

    def insert(self, rows, *, count=None):
        """Add one row (a dict) or several (a list of dicts). A column that
        a row leaves out takes its default."""
        return self._change("POST", rows, count)

    def upsert(self, rows, *, on_conflict=None, ignore_duplicates=False, count=None):
        """Add rows, or update the ones that already exist. ``on_conflict``
        names the unique columns to match on; the primary key by default."""
        self._prefer.append(
            "resolution=" + ("ignore" if ignore_duplicates else "merge") + "-duplicates"
        )
        if on_conflict:
            self._params["on_conflict"] = on_conflict
        return self._change("POST", rows, count)

    def update(self, values, *, count=None):
        """Change the rows the filters match. Without a filter the project
        refuses, so a slip cannot change every row."""
        return self._change("PATCH", values, count)

    def delete(self, *, count=None):
        """Remove the rows the filters match. Without a filter the project
        refuses, so a slip cannot empty the table."""
        return self._change("DELETE", None, count)

    def _change(self, method, body, count):
        self._method = method
        self._body = body
        self._prefer.append("return=representation")
        if isinstance(body, (list, tuple)) and all(isinstance(row, dict) for row in body):
            # Rows need not name the same columns: a column a row leaves out
            # takes its default, as it would in a row of its own.
            names = list(dict.fromkeys(name for row in body for name in row))
            if any(len(row) != len(names) for row in body):
                self._params["columns"] = ",".join('"%s"' % name for name in names)
                self._prefer.append("missing=default")
        if count:
            self._prefer.append("count=" + count)
        return self

    # Which rows ---------------------------------------------------------

    def filter(self, column, operator, value):
        """Any filter the Data API knows, for example
        ``filter("tags", "cs", "{a,b}")``."""
        self._filters.append((column, operator + "." + literal(value)))
        return self

    def eq(self, column, value):
        return self.filter(column, "eq", value)

    def neq(self, column, value):
        return self.filter(column, "neq", value)

    def gt(self, column, value):
        return self.filter(column, "gt", value)

    def gte(self, column, value):
        return self.filter(column, "gte", value)

    def lt(self, column, value):
        return self.filter(column, "lt", value)

    def lte(self, column, value):
        return self.filter(column, "lte", value)

    def like(self, column, pattern):
        """Match text with % as the wildcard. Case matters."""
        return self.filter(column, "like", pattern)

    def ilike(self, column, pattern):
        """Match text with % as the wildcard. Case does not matter."""
        return self.filter(column, "ilike", pattern)

    def is_(self, column, value):
        """Compare with None, True or False."""
        return self.filter(column, "is", value)

    def in_(self, column, values):
        """The column is one of these values."""
        self._filters.append((column, "in.(" + ",".join(listed(v) for v in values) + ")"))
        return self

    def contains(self, column, value):
        """An array or JSON column holds all of this."""
        if isinstance(value, (list, tuple, set)):
            text = "{" + ",".join(listed(v) for v in value) + "}"
        elif isinstance(value, dict):
            text = json.dumps(value)
        else:
            text = str(value)
        self._filters.append((column, "cs." + text))
        return self

    def not_(self, column, operator, value):
        """The opposite of a filter: ``not_("status", "eq", "done")``."""
        self._filters.append((column, "not." + operator + "." + literal(value)))
        return self

    def or_(self, conditions):
        """Either of several conditions, written as the Data API writes
        them: ``or_("status.eq.open,priority.gt.3")``."""
        self._filters.append(("or", "(" + conditions + ")"))
        return self

    def match(self, values):
        """Every column equals its value in this dict."""
        for column, value in values.items():
            self.eq(column, value)
        return self

    # How to return them -------------------------------------------------

    def order(self, column, *, desc=False, nulls_first=None):
        part = column + (".desc" if desc else ".asc")
        if nulls_first is not None:
            part += ".nullsfirst" if nulls_first else ".nullslast"
        self._params["order"] = (
            self._params["order"] + "," + part if "order" in self._params else part
        )
        return self

    def limit(self, count):
        self._params["limit"] = str(int(count))
        return self

    def range(self, start, end):
        """Rows from position ``start`` to ``end``, both counted from 0."""
        self._params["offset"] = str(int(start))
        self._params["limit"] = str(int(end) - int(start) + 1)
        return self

    def single(self):
        """Expect exactly one row and return it as a dict. Anything else is
        an error."""
        self._one = "exactly"
        return self

    def maybe_single(self):
        """Return the one matching row as a dict, or None when there is
        none."""
        self._one = "maybe"
        return self

    # Send ---------------------------------------------------------------

    def execute(self):
        """Send the request and return a Response."""
        headers = dict(self._headers)
        if self._schema:
            headers["Accept-Profile" if self._method == "GET" else "Content-Profile"] = self._schema
        if self._prefer:
            headers["Prefer"] = ",".join(dict.fromkeys(self._prefer))
        if self._one:
            headers["Accept"] = "application/vnd.pgrst.object+json"
        if self._method in ("PATCH", "DELETE") and not self._filters:
            raise VelteError(
                "Add a filter such as eq() before %s, so it cannot touch every row."
                % ("update" if self._method == "PATCH" else "delete")
            )
        query = list(self._params.items()) + self._filters
        try:
            _, told, raw = self._http.send(
                self._method, self._path, query=query, body=self._body, headers=headers
            )
        except VelteError as refused:
            # No row at all, where one or none was acceptable.
            if self._one == "maybe" and refused.code == "PGRST116" and "0 rows" in str(
                refused.details or ""
            ):
                return Response(None)
            raise
        data = record(json.loads(raw.decode("utf-8"))) if raw.strip() else None
        if data is None and not self._one and self._method != "GET" and self._path.find("/rpc/") < 0:
            data = []
        count = None
        total = (told.get("Content-Range") or "").rpartition("/")[2]
        if total.isdigit():
            count = int(total)
        return Response(data, count)


class Data:
    """The Data API of one project, for one schema."""

    def __init__(self, http, schema=None):
        self._http = http
        self._schema = schema

    def table(self, name):
        return Query(self._http, "/rest/v1/" + name, self._schema)

    def rpc(self, name, params=None):
        """Call a database function. Filters and ``limit`` apply to what it
        returns, when it returns rows."""
        return Query(self._http, "/rest/v1/rpc/" + name, self._schema, "POST", params or {})
