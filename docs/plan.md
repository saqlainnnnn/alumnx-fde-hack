# Build plan

Deadline: 3 January 2027, 23:59 IST. No new features after the night of 2 January.

Last updated: 29 December 2026.

| # | Ticket | Blocked by | Status |
| --- | --- | --- | --- |
| | **Phase 1: Skeleton (29-30 Dec)** | | |
| 1 | Live skeleton | - | Built, not deployed |
| | **Phase 2: Chat (30-31 Dec)** | | |
| 2 | Knowledge Base answers | 1 | Built |
| 3 | Planner | 2 | Built |
| 4 | Chat list and history | 2 | Built |
| 5 | Background queue and long chats | 2 | Built |
| 6 | Token and cost display | 3 | Built |
| 7 | Limits and failures | 3 | Built |
| | **Phase 3: Resume to jobs (31 Dec-1 Jan)** | | |
| 8 | Job search without a resume | 3 | Built |
| 9 | Resume to profile | 3, 5 | Built |
| 10 | Ranked job matches | 8, 9 | In progress |
| 20 | Switch all stages to Gemini 3.1 Flash-Lite | - | **Next** |
| 21 | Section-based Knowledge Base retrieval | 3 | **Next** |
| 11 | Memory and resume controls | 9 | To do |
| 12 | Mixed requests | 10, 11 | To do |
| | **Phase 4: Dashboard (1-2 Jan)** | | |
| 13 | Ratings and AI sentiment | 5 | To do |
| 14 | Dashboard | 3, 13 | To do |
| 15 | Conversation details | 10, 14 | To do |
| | **Phase 5: Test and submit (2-3 Jan)** | | |
| 16 | Answer eval | 3, 20, 21 | To do |
| 17 | Load test | 7, 10, 13 | To do |
| 18 | Full live test | 4, 6, 11, 12, 15, 16, 17 | To do |
| 19 | Submission pack | 18 | To do |

If time runs short, cut in this order: the unanswered-questions list (15), the view and clear screen for memory (11), then mixed requests (12).

## How we work

- One ticket at a time. Build it, test it, then stop for review.
- The owner reviews and makes every commit. Tools and assistants never commit or push.
- Each ticket's acceptance criteria are in `.scratch/alumnx-agent/issues/`, which is on the owner's machine only.
- What to build is in [requirements.md](requirements.md) and [non-functional-requirements.md](non-functional-requirements.md). How it fits together is in [architecture.md](architecture.md).
- Setup and test commands are in the [README](../README.md).
