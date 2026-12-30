# Alumnx Agent

A WhatsApp-style AI agent for [Alumnx AI Labs](https://alumnx.com). It answers questions about Alumnx programs, and turns a resume into a short list of matching jobs from the Alumnx Jobs portal.

Built as a solo entry for the Alumnx AI FDE Talent Hunt.

> **Status: in progress.** Sign-in, chat history, streamed answers from the Knowledge Base, job search by role or skill, and reading a resume into a profile work locally. The rest of this README describes the plan. The live link and measured results will be added once they exist.

## What it will do

- **Chat:** answers Alumnx questions using only the official Knowledge Base, and says so when the answer is not there. Chats are saved, and users can come back to them.
- **Resume to jobs:** reads a PDF or DOCX resume, searches the Alumnx Jobs portal, and recommends up to 5 jobs. Each has a one-line reason and the portal's own link.
- **Dashboard:** shows question types, sentiment, feedback, tokens and cost. Ratings from users and sentiment judged by AI are always kept separate.

## How it works

A planner (one small Gemini call) picks which tools a message needs, and the backend runs them.

![Flowchart of the agent, its tools and the data flow](docs/architecture.png)

| Piece | Technology | Planned host |
| --- | --- | --- |
| Chat and dashboard | Next.js, TypeScript, Tailwind | Vercel |
| API and background worker | FastAPI | Render |
| Database and job queue | Postgres | Supabase |
| AI model | Gemini API | Google |
| Job search | Alumnx Jobs MCP server | Alumnx |

## Run it locally

You need Docker, [uv](https://docs.astral.sh/uv/), Node.js 22, a [Gemini API key](https://aistudio.google.com/api-keys) and your personal link from the [Alumnx Jobs portal](https://alumnx.com/jobs).

1. Start Postgres:
   ```bash
   docker run -d --name alumnx-fde-db -e POSTGRES_PASSWORD=local -e POSTGRES_DB=alumnx -p 127.0.0.1:5544:5432 postgres:17-alpine
   ```
2. Create your settings file, then add your key after `GEMINI_API_KEY=` and your portal link after `ALUMNX_MCP_URL=`. Without the link, chat works but job search is unavailable:
   ```bash
   cp .env.example .env
   ```
3. Start the backend. It creates its own tables:
   ```bash
   cd backend
   uv run uvicorn app.main:app --port 8100
   ```
4. In another terminal, start the site, then open http://localhost:3000:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

The backend tests use a fake Gemini and a fake jobs portal, so they are free to run. Create the test database once, then run them:

```bash
docker exec alumnx-fde-db createdb -U postgres alumnx_test
cd backend
uv run pytest
```

To check the planner with real Gemini calls (about 3 minutes, paced for a free key):

```bash
cd backend
uv run python -m evals.run_planner
```

## Main technical decisions

- **Section-based retrieval, no vector database.** The 7,114-token Knowledge Base is split along its 9 natural sections so tables stay intact. The planner picks 1–3 relevant sections per query (~1,500 tokens instead of the full document), avoiding embeddings and a separate vector DB. If it grew to hundreds of pages, `pgvector` in Postgres would make sense.
- **A planner instead of a free-running agent.** Gemini chooses the tools and our code runs them. This handles mixed requests while staying predictable and easy to test.
- **One Postgres for everything.** Chats, analytics and the job queue share one database, so there is no second service to run.
- **The model never writes job links.** It returns job IDs, and the backend adds the title and link from the portal. IDs the portal did not return are rejected.
- **Search only.** The code allows only the portal's two search tools. `post_job` is never called.

The reasons and trade-offs are in the [architecture document](docs/architecture.md).

## Privacy and security

- API keys and the MCP link are kept in environment variables, never in the code.
- The uploaded resume file is deleted once its text is extracted. Users can delete the rest at any time, and it is removed automatically after 30 days.
- Users see only their own chats. The dashboard needs an admin login.
- Only made-up resumes are used for testing.

## Progress

- [x] Requirements and architecture
- [ ] Working skeleton: sign-in, saved messages and streaming (works locally, not deployed yet)
- [ ] Scope 1: chat, with token and cost tracking
- [ ] Scope 2: resume to jobs
- [ ] Scope 3: dashboard, feedback and sentiment
- [ ] Evaluation and load test
- [ ] Deployment
- [ ] Setup instructions, live link and measured results in this README

## Documents

- [Build plan and status](docs/plan.md)
- [Architecture](docs/architecture.md)
- [What the jobs portal returns](docs/jobs-portal.md)
- [Functional requirements](docs/requirements.md)
- [Non-functional requirements](docs/non-functional-requirements.md)
