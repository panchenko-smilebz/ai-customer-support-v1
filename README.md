# AI Customer Support

An email support agent that reads a Gmail inbox, answers routine customer questions from a knowledge base, and hands everything else to a person.

Small support teams answer the same questions over and over: which size to buy, how to fix a slow leak, how returns work. This project answers those in the customer's language. Refund requests, angry customers, and anything the knowledge base does not cover go to a colleague, and the customer gets a short acknowledgement.

The sample setup is for Harbor & Pine, a fictional home and outdoor store that sells paddle boards and shelving on Amazon.

## How it works

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 320, "nodeSpacing": 45, "rankSpacing": 50}}}%%
flowchart LR
    inbox("📥 <b>Gmail inbox</b><br/>new message")
    classifier("🔎 <b>Classifier</b><br/>Claude Haiku")
    agent("💬 <b>Support agent</b><br/>Claude Sonnet")
    rules("🐍 <b>Python rules</b><br/>final decision")
    kb[("📚 <b>Knowledge base</b><br/>Postgres")]

    skip("💤 <b>Skip</b><br/>no reply")
    human("🙋 <b>Hand over to a person</b><br/>acknowledge and label")
    reply("✅ <b>Send the reply</b><br/>in the same thread")

    inbox --> classifier
    inbox -->|"automatic or<br/>escalated"| skip
    classifier -->|routine| agent
    classifier -->|"sensitive or<br/>attachments"| human
    kb -.-> agent
    agent -->|draft| rules
    rules -->|safe| reply
    rules -->|not safe| human

    classDef data fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a8a
    classDef ai fill:#ede9fe,stroke:#7c3aed,stroke-width:2px,color:#4c1d95
    classDef code fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#78350f
    classDef good fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef person fill:#ffe4e6,stroke:#e11d48,stroke-width:2px,color:#881337
    classDef muted fill:#f1f5f9,stroke:#64748b,stroke-width:2px,color:#334155

    class inbox,kb data
    class classifier,agent ai
    class rules code
    class reply good
    class human person
    class skip muted
```

1. The **poller** looks for inbox messages without the `ai-processed` label. It skips automatic mail, the bot's own mail, and threads a person has taken over.
2. The **classifier** picks a knowledge base section and flags emails that need a person.
3. The **support agent** reads the relevant sections and drafts a reply. It also reports any product problem as structured data.
4. **Python code makes the final decision.** The models propose, and [`app/ai/decide.py`](app/ai/decide.py) and [`app/ai/rules.py`](app/ai/rules.py) decide whether to send the draft or escalate.

## Screenshots

The **Tickets** tab, with a question the bot answered by itself:

![Tickets tab with a customer question about board size and the automatic reply](docs/images/dashboard-tickets.png)

An escalated email in Gmail. The customer gets an acknowledgement, and the thread gets the `needs-human` label:

![Gmail thread with an acknowledgement and the ai-processed and needs-human labels](docs/images/gmail-reply.png)

The **Knowledge base** tab, where you edit what the bot knows:

![Knowledge base editor with the entry "What is in the box" open](docs/images/dashboard-knowledge-base.png)

## Features

- **Knowledge-grounded answers.** The agent is instructed to answer with facts from the knowledge base and to escalate when they are not enough. These are instructions to a model, so a wrong answer is still possible.
- **Escalation with a proposed action.** For known product problems, the ticket tells your colleague what to do next, for example `ship-part` or `new-board`.
- **Replies in the customer's language**, inside the original Gmail thread.
- **Web dashboard** for processing events, ticket conversations, and knowledge base edits.
- **Manual inbox check** from the dashboard or through the API, without waiting for the next polling cycle.
- **Evals** that check the classification and the reply-or-escalate decision on 18 sample emails.

## Stack and requirements

| Part | Technology |
| --- | --- |
| Language | Python 3.13 |
| Backend | FastAPI |
| AI framework | Pydantic AI |
| AI models | Anthropic Claude Haiku 5.5 (classifier), Claude Sonnet 5.5 (agent); both configurable |
| AI capabilities | Structured output, tool calling |
| AI evaluation | Pydantic Evals |
| Email integration | Gmail API, OAuth 2.0 |
| Database | PostgreSQL, Supabase |
| Database driver | psycopg 3 |
| Frontend | React 19, TypeScript |
| UI | Tailwind CSS 4, shadcn/ui |
| Build tool | Vite |
| Package management | uv, npm |
| Containerization | Docker, Docker Compose |
| CI/CD | GitHub Actions |
| Infrastructure | Hostinger VPS |
| Authentication | HTTP Basic authentication |

Hostinger is the current hosting provider, not a requirement. The application runs on any machine that meets the requirements below.

You need:

- [uv](https://docs.astral.sh/uv/)
- Node.js 22 and npm, to run the dashboard without Docker
- Docker with Compose, to run everything in containers
- A Gmail account and a Google Cloud project with the Gmail API enabled
- A Postgres database, such as a [Supabase](https://supabase.com) project
- To apply the database migration, one of:
  - [Supabase CLI](https://supabase.com/docs/guides/local-development/cli/getting-started), for a Supabase project
  - [`psql`](https://www.postgresql.org/docs/current/app-psql.html), the PostgreSQL client, for any Postgres database; it is included in the [PostgreSQL downloads](https://www.postgresql.org/download/)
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
| `DASHBOARD_PASSWORD` | For the dashboard | Dashboard password. While it is empty, every request to the protected `/api` endpoints is rejected, so nobody can log in |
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

### Checking the inbox manually

Click **Check inbox now** on the dashboard's **Events** tab, or call the endpoint behind it with the dashboard login:

```bash
curl -X POST -u admin http://127.0.0.1:8080/api/poll
```

`curl` asks for the password. The request runs one polling cycle, waits for it to finish, and returns the number of messages it found, for example `{"messages":2}`. Like the poller, it sends real emails.

### Working with escalated threads

The bot stays silent in a thread while any of its messages has the `needs-human` label. Remove the label in Gmail to let it answer new messages there again.

### Running the evals

```bash
uv run python -m evals.run_evals
```

This runs the 18 emails in [`evals/golden_emails.py`](evals/golden_emails.py) through the AI decision pipeline and prints a report. For each email, it checks the knowledge base section picked by the classifier and the final decision to reply or escalate. When the classifier escalates an email, the support agent model is not called. The run needs the database and uses paid API calls, but sends no email.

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
├── docs/images/          # README screenshots
├── evals/                # Sample emails and the eval runner
├── knowledge_base/       # Markdown source of the knowledge base
├── scripts/              # Gmail token, Gmail check, knowledge base seeding
├── supabase/             # Supabase config and SQL migrations
├── .github/workflows/    # Deployment on push to main
├── Dockerfile
├── LICENSE
└── docker-compose.yml
```

## Deployment

Every push to `main` runs [`deploy.yml`](.github/workflows/deploy.yml), which can also be started manually. It connects to the server over SSH and sends the `deploy` command. The server must handle that command itself; its script is not part of this repository.

The workflow needs these repository secrets: `SSH_HOST`, `SSH_PORT`, `SSH_USER`, `SSH_PRIVATE_KEY`, and `SSH_KNOWN_HOSTS`.

### Accessing the remote dashboard

Compose publishes the app on the server's loopback interface (`127.0.0.1`) only, so the dashboard is not directly accessible over the internet. The current way to reach it is SSH local port forwarding. Run this on your own computer:

```bash
ssh -N \
  -i ~/.ssh/your-key \
  -L 8080:localhost:8080 \
  deploy@<VPS_IPV4>
```

Replace the key path, the username, and the server address with your own values. If the server uses a custom SSH port, add `-p <port>`.

Keep the SSH session running, open <http://localhost:8080>, and log in with `DASHBOARD_USERNAME` and `DASHBOARD_PASSWORD` from the server's `.env`. If port 8080 is already in use on your computer, change the first number in `-L` and open that port instead.

The SSH account and key must permit local port forwarding. Use your own SSH credentials, not the CI/CD key in `SSH_PRIVATE_KEY`, which is only meant for the `deploy` command.

To open the app to the internet instead, put it behind a reverse proxy with HTTPS, because HTTP Basic authentication does not encrypt the password.

## Status and limitations

Version 0.1.0. This is a completed v1 learning project, not a production-ready product.

- The agent has no access to real order data: order dates and details, current shipping and delivery status, or purchase history. Requests that need a real order record must go to a person, and the models are instructed to escalate them. General questions about shipping and orders can still be answered from the knowledge base.
- Emails with attachments are always escalated; the bot does not read attachments.
- If processing fails after a reply was sent, the retry can send a second reply.
- After 3 failed attempts, the bot adds the `ai-processed` label so that the message is not picked up again. If adding the label fails, further attempts can follow, so 3 is not a hard limit.
- Each polling cycle fetches up to 10 messages. The rest wait for a later cycle.
- The dashboard shows up to 100 recent processing events and up to 100 recent tickets. There is no pagination.
- If the poller is killed while processing a message, that message stays in `processing` and is not retried.
- The dashboard cannot send replies, change ticket status, or add and delete knowledge base entries.
- Replies that colleagues send from Gmail are not saved to the ticket in the dashboard.
- There is one shared dashboard login, with no user accounts or roles.
- There are no unit tests; the evals cover the AI decisions only.

## Roadmap

Unchecked items are planned work, not existing functionality, and have no release dates.

### v1 — Learning (Completed)

- [x] Gmail API integration
- [x] Email polling
- [x] AI-powered email classification
- [x] Knowledge base integration
- [x] AI-generated customer replies
- [x] Human escalation
- [x] Structured output and tool calling
- [x] Deterministic Python decision rules
- [x] AI evaluations
- [x] Web dashboard
- [x] Basic dashboard authentication
- [x] Docker deployment
- [x] Automated deployment with GitHub Actions

### v2 — Self-hosted & Functional

- [ ] Replace the Anthropic API with a locally hosted LLM
- [ ] Migrate from Supabase Cloud to self-hosted Supabase
- [ ] Replace email polling with event-driven processing using webhooks
- [ ] Integrate real order data, allowing the agent to retrieve and verify order details, dates, and delivery status
- [ ] Implement secure dashboard authentication using Supabase Auth
- [ ] Add email and password authentication
- [ ] Add Google OAuth authentication with support for additional OAuth providers
- [ ] Add password recovery and two-factor authentication
- [ ] Implement invitation-only registration
- [ ] Implement secure sessions and server-side access protection
- [ ] Configure a custom dashboard domain and HTTPS
- [ ] Configure a reverse proxy and automatic TLS certificate renewal

### v3 — Production-ready

- [ ] Introduce message queues
- [ ] Introduce background workers
- [ ] Implement reliable retries with exponential backoff
- [ ] Add LLM tracing and observability
- [ ] Introduce a workflow engine

## License

Released under the [MIT License](LICENSE).
