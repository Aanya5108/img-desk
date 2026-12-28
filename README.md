# IMG Desk

A ticketing, issue tracking and incident desk for the systems maintained by the Information Management Group, IIT Roorkee.

IMG maintains Channel i (Omniport), Chakra, Noticeboard and the main institute website. Requests to fix or change them arrive by email, phone, WhatsApp and the Omniport Helpcentre, with no single place to see what is open, who owns it, or how the same thing was fixed last time. IMG Desk brings all of that into one tracker, records how each issue was resolved, and exposes that knowledge to AI coding assistants over the Model Context Protocol.

## Features

- Reporter portal for authorities: raise an issue with attachments, follow its status, reply, reopen.
- Issue tracking for developers: triage inbox, list and board views, labels, assignees, identifiers such as `CHK-142`.
- Five roles assigned per App, so one person can be a Maintainer of one App and a Developer on another.
- Sign in with Channel i, or with an email address confirmed by a one-time code.
- Incidents with severity, an acknowledgement clock with escalation, a live timeline and resolution metrics.
- Workbooks written after an issue is fixed, which a maintainer can promote into the App's runbook.
- Documentation imported from each App's Git repositories and searchable by section.
- An MCP server with twelve tools, so a developer can work on issues from an AI assistant.
- Live updates for comments, board moves and incident timelines.

## Built with

Django, Django REST Framework, PostgreSQL 16, Redis, Django Channels, Celery, the MCP Python SDK, and React with TypeScript for the frontend.

All business logic lives in one service layer. The REST API, the MCP tools and the background jobs all call it, so no rule is written twice.

## Running it

Requires Python 3.13, PostgreSQL 16 and Redis.

```
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

createdb img_desk
cd backend
cp .env.example .env
python manage.py migrate
python manage.py seed
```

Set `DB_USER` in `.env` to your own system username before running `migrate`.

Then start three processes, each in its own terminal:

```
uvicorn config.asgi:application --reload --port 8000
celery -A config worker --loglevel=info
celery -A config beat --loglevel=info
```

| What | Where |
|---|---|
| Admin | http://127.0.0.1:8000/admin/ |
| REST API | http://127.0.0.1:8000/api/ |
| MCP server | http://127.0.0.1:8000/mcp/ |

Run the tests with `python manage.py test`.

## MCP tools

Every tool acts as the token's owner, with that person's per-App permissions.

**Read:** `list_apps`, `list_labels`, `list_issues`, `my_issues`, `get_issue`, `search_workbooks`, `get_runbook`, `search_docs`

**Write:** `add_comment`, `update_issue`, `link_commit`, `draft_workbook`

**Prompt:** `fix_issue(issue_id)` - fetch the issue, search past workbooks and docs, propose a fix, draft a workbook.

`seed` prints an access token. To connect an assistant:

```
claude mcp add --transport http img-desk http://127.0.0.1:8000/mcp/ \
  --header "Authorization: Bearer YOUR_TOKEN"
```

## Documentation

- [`docs/proposal.pdf`](docs/proposal.pdf) - feature list, database design, wireframes and MCP tool specification
- [`docs/images/`](docs/images/) - ER diagram and wireframes
