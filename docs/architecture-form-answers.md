# Architecture form answers

## Your agent

Alumnx Agent is a WhatsApp-style web chat for engineers with two questions: "Which program is right for me?" and "Which jobs can I get?" It answers questions about Alumnx programs, fees, dates and careers using only the official Knowledge Base, and says so when the answer is not there. It also reads an uploaded resume (PDF or Word), searches the Alumnx Jobs portal, and recommends up to 5 suitable jobs, each with a one-line reason and the portal's own link. Chats are saved, and a new chat remembers the user's profile and goals. The Alumnx team gets a dashboard showing question types, sentiment, feedback, tokens and cost.

## Architecture

1. The user sends a message or resume in the Next.js chat. The FastAPI backend saves it first, so it is never lost.
2. A planner (one small Gemini 3.1 Flash-Lite call) picks one or more tools, selects the 1–3 relevant Knowledge Base sections from a 9-section index, and labels the question type. One message can ask about programs and jobs together.
3. Alumnx question -> answer_from_kb: Gemini 3.1 Flash-Lite answers using only the selected Knowledge Base sections (~1,500 tokens instead of the full 7,114-token document), and the reply streams into the chat. Because the KB has 9 structured sections, planner-based section routing avoids embeddings and a vector database while keeping tables intact.
4. Resume -> read_resume -> search_jobs -> rank_jobs: a background worker extracts the profile, calls both Alumnx MCP search tools, removes duplicates and clear mismatches, then scores the remaining jobs against the resume. The chat shows progress.
5. Job request without a resume -> search_jobs: keyword results, marked as not personalised.
6. The model returns only job IDs, scores and reasons. The backend adds the title and link from the portal, so jobs and links cannot be invented.
7. The reply appears in the chat with its token count and cost.
8. The user can rate it Happy, Neutral or Not happy (Human Provided). If a conversation has no rating, the agent judges its sentiment (AI Evaluated). The two are stored in separate tables.
9. Everything is stored in Postgres and shown on a dashboard behind an admin login.

If the jobs portal is down, chat keeps working and the user is told job search is unavailable.

## Your tools

- Gemini API (Gemini 3.1 Flash-Lite across all stages by default, configurable per stage): planning, answers, resume reading, job ranking, chat summaries, sentiment
- Alumnx Jobs MCP server: search_jobs_by_keyword and search_jobs_by_resume only. post_job is blocked in code.
- Agent tools: answer_from_kb, read_resume, search_jobs, rank_jobs
- Next.js, TypeScript and Tailwind on Vercel: chat and dashboard
- FastAPI on Render: backend and background worker
- Postgres on Supabase: chats, resume profiles, feedback, usage log and background job queue

## Link to your flowchart

Upload docs/architecture.png to Google Drive, set access to "Anyone with the link", and paste the link.
