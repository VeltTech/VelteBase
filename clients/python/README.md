# velte-client

The client for Python applications that use a Velte project: tables, sign-in,
files and functions. It uses only Python's standard library, so installing it
installs nothing else. Python 3.9 or newer.

Install it from your Velte console. The exact command, with your console's
address, is on the project's **Connect** screen under **App code**.

```python
from velte_client import create_client, load_env

load_env()  # reads VELTE_URL and VELTE_KEY from .env
velte = create_client()

rows = velte.table("tasks").select("*").eq("done", False).limit(5).execute().data
```

`VELTE_URL` is the Project URL and `VELTE_KEY` the publishable key, both from
Connect. They can also be passed in: `create_client(url, key)`. What that key may read and change is decided by the access rules on
your tables. Use the secret key only in code that runs on a server you control.

## Tables

```python
tasks = velte.table("tasks")
tasks.insert({"title": "Write the first task"}).execute()
tasks.update({"done": True}).eq("id", 1).execute()
tasks.delete().eq("id", 1).execute()
page = velte.table("tasks").select("id, title", count="exact").order("id", desc=True).range(0, 9).execute()
page.data, page.count
velte.rpc("function_name", {"argument": 1}).execute()
```

Filters: `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `like`, `ilike`, `is_`, `in_`,
`contains`, `not_`, `or_`, `match`, and `filter` for anything else. `single()`
returns one row as a dict, `maybe_single()` one row or `None`. An update or
delete without a filter is refused before it is sent.

## Sign-in

```python
velte.auth.sign_up(email="ada@example.com", password="a long password")
velte.auth.sign_in_with_password(email="ada@example.com", password="a long password")
velte.auth.get_user().email
velte.auth.sign_out()
```

After signing in, every other request is made as that user.

## Files and functions

```python
files = velte.storage.from_("documents")
files.upload("notes/today.txt", b"hello")
files.download("notes/today.txt")
files.create_signed_url("notes/today.txt", 60)
velte.functions.invoke("hello", body={"name": "Ada"})
```

## When something is refused

Every refusal raises `VelteError`, with `message`, `code`, `details`, `hint`
and the HTTP `status`.

Live changes (Realtime) are not in this client; use the JavaScript client for
those.
