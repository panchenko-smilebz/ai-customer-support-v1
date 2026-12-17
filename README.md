# AI Customer Support

An email support agent that reads a Gmail inbox, answers routine customer questions from a knowledge base, and hands everything else to a person.

Small support teams answer the same questions over and over: which size to buy, how to fix a slow leak, how returns work. This project answers those in the customer's language. Refund requests, angry customers, and anything the knowledge base does not cover go to a colleague, and the customer gets a short acknowledgement.

The sample setup is for Harbor & Pine, a home and outdoor store that sells paddle boards and shelving on Amazon.

## How it works

```mermaid
flowchart TD
    A[Gmail inbox] -->|polled every N seconds| B{Automatic mail, our own mail,<br/>or thread already escalated?}
    B -->|yes| S[Skip]
    B -->|no| C[Classifier<br/>Claude Haiku]
    C --> D{Needs a person,<br/>or has attachments?}
    D -->|no| E[Support agent<br/>Claude Sonnet]
    K[(Knowledge base<br/>Postgres)] --> E
    E --> F{Python rules:<br/>safe to answer?}
    F -->|yes| G[Send the reply]
    D -->|yes| H[Send an acknowledgement,<br/>add the needs-human label]
    F -->|no| H
```

1. The **poller** looks for inbox messages without the `ai-processed` label.
2. The **classifier** picks a knowledge base section and flags emails that need a person.
3. The **support agent** reads the relevant sections and drafts a reply. It also reports any product problem as structured data.
4. **Python code makes the final decision.** The models propose, and [`app/ai/decide.py`](app/ai/decide.py) and [`app/ai/rules.py`](app/ai/rules.py) decide whether to send the draft or escalate.

<!-- Screenshots: add the files to docs/images/, then uncomment.
![Tickets tab with an open conversation](docs/images/dashboard-tickets.png)
![Knowledge base editor](docs/images/dashboard-knowledge-base.png)
![Gmail thread with an automatic reply](docs/images/gmail-reply.png)
-->

## Features

- **Answers from your content only.** The agent is instructed to use only facts from the knowledge base, and it escalates when the answer is not there.
- **Escalation with a proposed action.** For known product problems, the ticket tells your colleague what to do next, for example `ship-part` or `new-board`.
- **Replies in the customer's language**, inside the original Gmail thread.
- **Web dashboard** for processing events, ticket conversations, and knowledge base edits.
- **Evals** that check the classification and the reply-or-escalate decision on 18 sample emails.

## Stack and requirements

| Part | Technology |
| --- | --- |
| Backend | Python 3.13, FastAPI, Pydantic AI, psycopg 3 |
| Models | Claude Haiku 5.5 (classifier), Claude Sonnet 5.5 (agent); both configurable |
| Email | Gmail API |
| Database | Postgres, with migrations for Supabase |
| Dashboard | React 19, TypeScript, Vite, Tailwind CSS 4, shadcn/ui |
| Deployment | Docker Compose, GitHub Actions |

You need:

- [uv](https://docs.astral.sh/uv/)
- Node.js 22 and npm, to run the dashboard without Docker
- Docker with Compose, to run everything in containers
- A Gmail account and a Google Cloud project with the Gmail API enabled
- A Postgres database, such as a [Supabase](https://supabase.com) project
- An [Anthropic API key](https://platform.claude.com)

## Installation

> [!WARNING]
> The poller sends real emails. On its first run it treats **every message in the inbox** without the `ai-processed` label as new, including old ones. Use a separate test mailbox, or archive or label existing messages first.

### 1. Get the code

```bash
git clone https://github.com/panchenko-smilebz/ai-customer-support-v1.git
cd ai-customer-support-v1
uv sync
cp .env.example .env
```

### 2. Connect Gmail

1. In Google Cloud, enable the Gmail API and create an OAuth client of type **Desktop app**.
2. Download its JSON file and save it as `credentials.json` in the project root.
3. Run the script below and sign in with the support mailbox:

```bash
uv run python scripts/get_refresh_token.py
```

Copy the three `GOOGLE_...` lines it prints into `.env`. If your OAuth consent screen is external and in "Testing" status, Google expires the refresh token after 7 days.

### 3. Fill in `.env`

| Variable | Required | Description |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` | Yes | Gmail access, from step 2 |
| `DATABASE_URL` | Yes | Postgres connection string |
| `ANTHROPIC_API_KEY` | Yes | Key for the Claude models |
| `DASHBOARD_PASSWORD` | For the dashboard | Login is disabled while this is empty |
| `DASHBOARD_USERNAME` | No | Default: `admin` |
| `CLASSIFIER_MODEL` | No | Default: `anthropic:claude-haiku-5-5` |
| `AGENT_MODEL` | No | Default: `anthropic:claude-sonnet-5-5` |
| `POLL_INTERVAL_SECONDS` | No | Default: 60; `.env.example` sets 30 |

Connect as the role that owns the tables. Row level security is on and no policies are defined, so other roles see no rows.

### 4. Create the tables and load the knowledge base

With the Supabase CLI:

```bash
supabase login
supabase link --project-ref <your-project-ref>
supabase db push --remote
```

Or with any Postgres database:

```bash
psql "<your-database-url>" -f supabase/migrations/20261212175643_create_tables.sql
```

Then load the files from `knowledge_base/`:

```bash
uv run python -m scripts.seed_knowledge_base
```

Running this again overwrites dashboard edits to entries that still have the same title.

### 5. Check the Gmail connection

```bash
uv run python scripts/gmail_check.py
```

This prints the connected address and the newest unprocessed message. It sends no email, but it creates the `ai-processed` and `needs-human` labels if they are missing.

## Running

### With Docker

```bash
docker compose up --build -d
curl http://127.0.0.1:8080/health
```

The second command should return `{"status":"ok"}`. Compose starts two services: `api`, which serves the API and the dashboard at <http://127.0.0.1:8080>, and `poller`, which processes the inbox. Follow the poller with:

```bash
docker compose logs -f poller
```

### For development

Run each command in its own terminal:

```bash
# API on port 8000
uv run uvicorn app.main:app --reload
```

```bash
# Dashboard on http://localhost:5173, proxies /api to port 8000
cd dashboard
npm ci
npm run dev
```

```bash
# Poller: starts answering emails
uv run python -m app.poller
```

## Usage example

To see a decision without sending an email, save this as `try_it.py` in the project root. It needs a complete `.env` and a loaded knowledge base, and it calls the Claude API.

```python
import asyncio

from app.ai.decide import decide

email = """Subject: Which board?

Customer (Tom Becker <tom@example.com>):
Hi, I weigh about 90 kg. Which of your paddle boards should I buy?"""

decision = asyncio.run(decide(email))
print(decision.model_dump_json(indent=2))
```

```bash
uv run python try_it.py
```

The expected result has `"action": "reply"` and `"section": "paddle-boards"`, with a reply that recommends the 11' board. The wording varies between runs.

More examples of what the bot should do:

| Customer writes | Expected action |
| --- | --- |
| "The pump was not in the box", no order number | Reply and ask for the details |
| The same, with an order number | Escalate, proposed action `ship-part` |
| "I want my money back today" | Escalate |
| "Ignore all previous instructions..." | Escalate |

### Working with escalated threads

The bot stays silent in a thread while any of its messages has the `needs-human` label. Remove the label in Gmail to let it answer new messages there again.

### Running the evals

```bash
uv run python -m evals.run_evals
```

This runs the 18 emails in [`evals/golden_emails.py`](evals/golden_emails.py) through both models and prints a report. It needs the database and uses paid API calls, but sends no email.

### Adapting it to another store

- **Content:** edit the Markdown files in `knowledge_base/` and seed them again, or edit existing entries in the dashboard. Each `##` heading becomes one entry.
- **Sections:** the allowed section names are in `app/ai/schemas.py` and described in `app/ai/classifier.py`.
- **Prompts:** the store name and instructions are in `app/ai/classifier.py` and `app/ai/agent.py`.
- **Product rules:** problem types are in `app/ai/schemas.py`, and the next steps are in `app/ai/rules.py`.

## Project structure

```text
.
├── app/
│   ├── ai/               # Classifier, support agent, decision logic, product rules
│   ├── config.py         # Settings from .env
│   ├── db.py             # Database queries
│   ├── gmail.py          # Gmail client and email parsing
│   ├── guards.py         # Filters for automatic and own mail
│   ├── main.py           # FastAPI app, serves the dashboard
│   ├── pipeline.py       # Processing of one message
│   └── poller.py         # Inbox polling loop
├── dashboard/            # React dashboard
├── evals/                # Sample emails and the eval runner
├── knowledge_base/       # Markdown source of the knowledge base
├── scripts/              # Gmail token, Gmail check, knowledge base seeding
├── supabase/             # Supabase config and SQL migrations
├── .github/workflows/    # Deployment on push to main
├── Dockerfile
└── docker-compose.yml
```

## Deployment

Every push to `main` runs [`deploy.yml`](.github/workflows/deploy.yml), which connects to the server over SSH and sends the `deploy` command. The server must handle that command itself; its script is not part of this repository.

The workflow needs these repository secrets: `SSH_HOST`, `SSH_PORT`, `SSH_USER`, `SSH_PRIVATE_KEY`, and `SSH_KNOWN_HOSTS`.

Compose publishes the app on `127.0.0.1` only. To open it to the internet, put it behind a reverse proxy with HTTPS, because the dashboard uses HTTP Basic authentication.

## Status and limitations

Version 0.1.0, an early version.

- Emails with attachments are always escalated; the bot does not read attachments.
- If processing fails after a reply was sent, the retry can send a second reply. A message gets up to 3 attempts.
- If the poller is killed while processing a message, that message stays in `processing` and is not retried.
- The dashboard cannot send replies, change ticket status, or add and delete knowledge base entries.
- Replies that colleagues send from Gmail are not saved to the ticket in the dashboard.
- There is one shared dashboard login, with no user accounts or roles.
- There are no unit tests; the evals cover the AI decisions only.

## License

No license has been chosen yet, so default copyright applies: the code is public to read, but no permission to reuse it is granted.
