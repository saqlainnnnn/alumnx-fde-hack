# Alumnx Agent: Architecture

This is the plan, not the finished product. Numbers marked *estimate* have not been measured yet. See also the [functional](requirements.md) and [non-functional](non-functional-requirements.md) requirements.

## The problem

Engineers come to Alumnx AI Labs with two questions: "Which program is right for me?" and "Which jobs can I get?" One chat should handle both. It answers from the official Knowledge Base and turns a resume into a short list of real openings from the Alumnx Jobs portal. The Alumnx team can see what people ask, how they feel and what it costs.

## Process flow

```mermaid
%%{init: {"theme":"default","flowchart":{"wrappingWidth":420,"nodeSpacing":45,"rankSpacing":38}}}%%
flowchart TD
    U(["User on phone or laptop"]) --> UI["WhatsApp-style chat<br/>Next.js"]
    UI -->|"message or resume"| API["FastAPI backend<br/>check login and limits, save the message first"]
    API --> P

    subgraph AGENT[" "]
        P["ALUMNX AGENT: Planner (Gemini 3.1 Flash-Lite)<br/>picks tools, question category, and 1–3 KB sections"]
        T1["Tool 1: answer_from_kb (Gemini 3.1 Flash-Lite)<br/>only the selected KB sections (~1.5k tokens),<br/>profile, summary, last 10 messages"]
        T2["Tool 2: read_resume (Gemini 3.1 Flash-Lite)<br/>extracts skills, experience,<br/>qualifications; file is then deleted"]
        T3["Tool 3: search_jobs<br/>allowlist: 2 search tools only"]
        T4["Tool 4: rank_jobs (Gemini 3.1 Flash-Lite)<br/>remove duplicates and clear mismatches,<br/>then score against the resume"]
        P -->|"Alumnx question + section IDs"| T1
        P -->|"resume uploaded"| T2
        P -->|"wants jobs"| T3
        T2 --> T3
        T3 -->|"has a resume"| T4
    end

    T3 <--> MCP[["Alumnx Jobs MCP<br/>search_jobs_by_keyword<br/>search_jobs_by_resume"]]

    T1 --> A1["Streamed answer,<br/>or 'I don't have that information'"]
    T3 -->|"no resume"| A2["Keyword results,<br/>marked not personalised"]
    T3 -.->|"portal is down"| A3["'Job search is unavailable',<br/>chat keeps working"]
    T4 --> A4["Up to 5 jobs: title, why it fits,<br/>exact link from the portal"]

    A1 --> REPLY["Reply in chat<br/>with tokens and cost"]
    A2 --> REPLY
    A3 --> REPLY
    A4 --> REPLY

    REPLY -->|"user rates it: Happy / Neutral / Not happy"| H["Human Provided"]
    REPLY -->|"no rating after 10 quiet minutes"| S["AI Evaluated<br/>Gemini judges the conversation"]
    REPLY --> DB
    H --> DB[("Postgres<br/>chats, resume profiles, background jobs,<br/>feedback, AI sentiment, token and cost log")]
    S --> DB
    DB --> D["Analytics dashboard<br/>admin login"]

    classDef agent fill:#fff8e1,stroke:#f9a825,color:#3e2c00
    classDef tool fill:#e3f2fd,stroke:#1565c0,color:#0d2b45
    classDef ext fill:#fff3e0,stroke:#e65100,color:#4a2500
    classDef store fill:#ede7f6,stroke:#5e35b1,color:#2a1458
    classDef out fill:#e8f5e9,stroke:#2e7d32,color:#12351a
    class P agent
    class T1,T2,T3,T4 tool
    class MCP ext
    class DB store
    class A1,A2,A3,A4,REPLY,H,S,D out
    style AGENT fill:#fafafa,stroke:#9e9e9e
```

## How a message is handled

Every message is saved before any AI call, so a failure never loses it. Then the planner, one small Gemini 3.1 Flash-Lite call, returns a short list of tools to run, selects 1–3 relevant Knowledge Base sections (or none for greetings/out-of-scope messages), labels the question type, and notes any goals the user states.

- **Alumnx question:** the answer streams into the chat straight away.
- **Resume upload:** a background worker extracts the text, builds the profile, deletes the file, searches the portal and ranks the jobs. The chat shows progress at each step.
- **Job request:** this joins the same flow at the search step. Without a resume, it returns keyword results marked as not personalised.
- **Mixed request:** the Knowledge Base answer comes first, then the jobs follow as a second message.

After the reply, the user can rate it. If a conversation has no rating after 10 quiet minutes, Gemini judges its sentiment.

## The agent's tools

| Tool | What it does | Uses |
| --- | --- | --- |
| `answer_from_kb` | Answers Alumnx questions from the selected KB sections, or says the answer is not there | Gemini 3.1 Flash-Lite, KB sections |
| `read_resume` | Turns a PDF or DOCX into skills, experience and qualifications | Text extraction, Gemini 3.1 Flash-Lite |
| `search_jobs` | Runs the portal's resume search plus up to 3 keyword searches | Alumnx Jobs MCP server |
| `rank_jobs` | Merges results, drops clear mismatches, scores the rest and gives a one-line reason | Python, Gemini 3.1 Flash-Lite |

`post_job` is never called. The code allows only the two search tools, and a test enforces it.

## System pieces

| Piece | Role | Planned host |
| --- | --- | --- |
| Next.js, TypeScript, Tailwind | Chat and dashboard | Vercel |
| FastAPI | API, streamed replies and the background worker | Render |
| Postgres | All stored data, including the background job queue | Supabase |
| Gemini API | Planning, answers, resume reading, ranking, summaries, sentiment | Google |

The database has 11 tables: `users`, `sessions`, `conversations`, `messages`, `daily_use`, `resume_uploads`, `resumes`, `background_jobs`, `llm_calls`, `feedback` and `ai_sentiment`.

## Key decisions

- **A planner, not a free-running agent.** Gemini chooses the tools and our code runs them. It handles mixed requests, and stays predictable, cheap and easy to test.
- **Section-based KB retrieval, no vector database.** The Knowledge Base (7,114 tokens) is split along its 9 natural numbered sections/subsections (167 to 1,740 tokens each) so tables like fees, GST, and schedules are never cut in half. The planner sees a ~120-token section index and picks 1–3 relevant sections (0 for greetings/out-of-scope), cutting KB input from ~7.1k tokens to ~1,500 tokens on a typical query without needing embeddings, a vector DB, or paid prompt-cache storage. If the KB later grows to hundreds of pages or multiple documents, `pgvector` can be enabled in the same Postgres database.
- **Gemini 3.1 Flash-Lite across all stages by default.** It costs $0.25 per 1M input tokens and $1.50 per 1M output tokens (40% cheaper on output than 3.5 Flash-Lite, with the same 1M context window). The model is configured per stage in `models.toml`, so only a stage that fails our answer/ranking eval would move to a stronger model.
- **The model never writes a job link.** It returns job IDs, scores and reasons. The backend rejects any ID the portal did not return, then adds the real title and link.
- **Memory stays small.** Each answer gets the user's profile, a running summary and the last 10 messages, not the full history.
- **The worker runs inside the API process.** This fits free hosting. Its queue is in Postgres, so unfinished work resumes after a restart. The worker can later move to its own process.
- **Two separate tables for sentiment.** Human ratings are in `feedback` and AI judgements in `ai_sentiment`, so they cannot be mixed.

## Safety and limits

- API keys and the MCP link stay in environment variables. Keys, the link and resume text are never logged.
- An uploaded file is opened in a separate process with memory and time limits and no access to our keys, so a hostile file can't harm the server.
- The uploaded file is deleted once its text is extracted. The text and profile are deleted after 30 days, or whenever the user asks.
- Users see only their own data. Admins can read chats, but resume summaries and job-match reasons are hidden.
- Resume and job text is treated as data, never as instructions.
- Gemini and MCP calls have timeouts. Gemini errors are retried with backoff, then the user sees a friendly message.
- Daily limits per user are 30 messages and 5 resumes. The app has a daily spend cap, starting at $20.

## Scale and cost

The target is 500 daily users sending about 10 messages each, with 50 chatting at once.

*Estimate:* about **$0.0014 (~₹0.12) per KB query** (~600 input + ~80 output tokens for planning, and ~2,200 input + ~350 output tokens for the answer). At 500 daily users × 10 messages + 100 resumes/day, total Gemini cost is roughly **$8 a day** (*estimate*). Measured numbers will replace this after testing.

## Still to confirm

- The Gemini rate limit on our project. At peak, 50 users could use roughly 1 million input tokens a minute (*estimate*), and cached tokens count in full.
- That streamed replies work when API calls are routed through the website's address. If not, the browser will call the API directly.

Prices are from the [official Gemini pricing page](https://ai.google.dev/gemini-api/docs/pricing), checked on 29 December 2026.
