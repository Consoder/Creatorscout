# Working on this project

1. Set it up as in the [README](README.md#run-it-on-your-computer).
2. Put a product rule in `services/`, never in a router or a page.
3. Change a writer's stage only through `pipeline.move()`, and call a model only through `llm.generate()`.
4. Changed a table? Add a migration; `alembic check` must report nothing.
5. Changed `help.txt`? Run `python -m app.teach`.
6. Changed a route? Run `python -m tests.routes` to refresh `docs/API.md`.
7. A new table belongs to a workspace (`Tenant` in `models.py`). A new list goes into `GETS` in `test_workspaces.py`.
8. A new page gets its three lines in `components/about.tsx`.
9. Run the tests listed in the README.

Words on screen are short and plain. Anything simulated says so.
