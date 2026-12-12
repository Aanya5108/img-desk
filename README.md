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

A single Django backend serves three consumers: the REST API, the WebSocket layer, and the MCP server. All business logic lives in one service layer that each of them calls, so an issue updated through MCP goes through exactly the same permissions and side effects as one updated in the browser.

- **Backend** - Django, Django REST Framework
- **Database** - PostgreSQL 15+, with full-text search over workbooks, runbooks and documentation
- **MCP server** - official MCP Python SDK over Streamable HTTP, served from the same backend
- **Real-time** - Django Channels
- **Background jobs** - Celery with Redis, for email, incident escalation timers and documentation sync
- **Frontend** - React 18+ with TypeScript, Redux Toolkit, Tailwind CSS
- **Deployment** - Docker Compose, bringing up Postgres, Redis, the backend, a Celery worker, Celery beat, the frontend and Nginx

## Documentation

Everything written lives in [`docs/`](docs/):

- [`proposal.pdf`](docs/proposal.pdf) - the Phase 1 proposal: feature list, database design, wireframes and the MCP tool specification
- [`images/`](docs/images/) - the ER diagram and the seven wireframes

## Status

Under development.

- [x] Phase 1 - Proposal, database design and wireframes
- [ ] Phase 2 - REST APIs, permissions, real-time layer, background tasks and the MCP server
- [ ] Phase 3 - Reporter portal and developer frontend
- [ ] Phase 4 - Dockerised deployment, seed data and the live MCP session
