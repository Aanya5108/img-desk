# IMG Desk

A ticketing, issue tracking and incident desk for the systems maintained by the Information Management Group, IIT Roorkee.

IMG maintains Channel i (Omniport), Chakra, Noticeboard and the main institute website. Requests to fix or change them arrive by email, phone, WhatsApp and the Omniport Helpcentre, with no single place to see what is open, who owns it, or how the same thing was fixed last time. IMG Desk brings all of that into one tracker, records how each issue was resolved, and exposes that knowledge to AI coding assistants over the Model Context Protocol.

## Key Features

- **Reporter portal** for authorities: raise an issue, follow a three-step status, reply on a public thread, reopen if the fix did not work.
- **Issue tracking** for developers: per-App sidebar, triage inbox, list and Kanban views, labels, sub-issues, related issues, and human-readable identifiers such as `CHK-142`.
- **Role-based access** with five roles assigned per App, so one person can be a Maintainer of one App and a Developer on another.
- **Incidents** with severity, an acknowledgement clock with escalation, a live timeline, and time-to-acknowledge and time-to-resolve metrics.
- **Workbooks**: structured records written after an issue is resolved, which maintainers can promote into a per-App runbook.
- **Documentation knowledge base** imported from each App's Git repositories and indexed by section.
- **MCP server** exposing twelve tools, so a developer can work on their issues from an AI coding assistant without opening the web UI.
- **Real-time updates** for comments, board moves and incident timelines.

## Architecture

A single Django backend serves three consumers: the REST API, the MCP server, and the background workers. All business logic lives in one service layer that each of them calls, so an issue updated through MCP goes through exactly the same permissions and side effects as one updated in the browser. No rule is written twice.

- **Backend** - Django, Django REST Framework
- **Database** - PostgreSQL 16, with full-text search over workbooks, runbooks and documentation
- **MCP server** - official MCP Python SDK over Streamable HTTP, mounted at `/mcp/` in the same process
- **Real-time** - Django Channels
- **Background jobs** - Celery with Redis, for email, incident escalation timers and documentation sync
- **Frontend** - React 18+ with TypeScript, Redux Toolkit, Tailwind CSS
- **Deployment** - Docker Compose

## Running it

Requires Python 3.13, PostgreSQL 16 and Redis.

```
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

createdb img_desk
cd backend
cp .env.example .env        # then edit DB_USER to your own
python manage.py migrate
python manage.py seed
python manage.py createsuperuser

uvicorn config.asgi:application --reload
```

The app runs ASGI rather than WSGI because the MCP server is mounted alongside Django in the same process.

| What | Where |
|---|---|
| Admin | http://127.0.0.1:8000/admin/ |
| REST API | http://127.0.0.1:8000/api/ |
| MCP server | http://127.0.0.1:8000/mcp/ |

`seed` prints an MCP access token when it runs. To connect an AI assistant:

```
claude mcp add --transport http img-desk http://127.0.0.1:8000/mcp/ \
  --header "Authorization: Bearer YOUR_TOKEN"
```

`/api/mcp-setup/` returns the same command with the current server address.

## MCP tools

Every tool acts as the token's owner, with that person's per-App permissions. An assistant connected with a Developer's token sees exactly what that Developer would see in the browser.

**Read:** `list_apps`, `list_labels`, `list_issues`, `my_issues`, `get_issue`, `search_workbooks`, `get_runbook`, `search_docs`

**Write (requires a token with the write scope):** `add_comment`, `update_issue`, `link_commit`, `draft_workbook`

**Prompt:** `fix_issue(issue_id)` - fetch the issue, search past workbooks for similar failures, search the App's docs, propose a fix, then draft a workbook.

`draft_workbook` only ever writes a draft. The assistant proposes; a person decides what becomes part of the App's permanent knowledge.

## Documentation

Everything written lives in [`docs/`](docs/):

- [`proposal.pdf`](docs/proposal.pdf) - the Phase 1 proposal: feature list, database design, wireframes and the MCP tool specification
- [`images/`](docs/images/) - the ER diagram and the seven wireframes

## Status

Under development.

- [x] Phase 1 - Proposal, database design and wireframes
- [x] Phase 2 - Models, permissions, service layer, REST API and MCP server
- [ ] Phase 3 - Reporter portal and developer frontend
- [ ] Phase 4 - Dockerised deployment, Celery workers and the live MCP session

Still to finish in Phase 2: Celery for escalation timers and email, Django Channels for live updates, and Channel i OAuth, which is waiting on credentials.
