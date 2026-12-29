# Alumnx Agent

A WhatsApp-style AI agent for [Alumnx AI Labs](https://alumnx.com). It answers questions about Alumnx programs, and turns a resume into a short list of matching jobs from the Alumnx Jobs portal.

Built as a solo entry for the Alumnx AI FDE Talent Hunt.

> **Status: design finished, app not built yet.** This README describes the plan. Setup steps, the live link and test results will be added as each part is built and tested.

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

## Main technical decisions

- **No vector database.** The whole Knowledge Base fits in the prompt, so searching it in pieces could only lose information. If it grew to hundreds of pages, RAG with pgvector would make sense.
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
- [ ] Scope 1: chat, with token and cost tracking
- [ ] Scope 2: resume to jobs
- [ ] Scope 3: dashboard, feedback and sentiment
- [ ] Evaluation and load test
- [ ] Deployment
- [ ] Setup instructions, live link and measured results in this README

## Documents

- [Architecture](docs/architecture.md)
- [Functional requirements](docs/requirements.md)
- [Non-functional requirements](docs/non-functional-requirements.md)
