# Alumnx Agent: Non-Functional Requirements

This is a hackathon build. We aim for something fast, safe and reliable enough to be judged, at no cost to the builder. All speed and scale figures are targets until measured.

## 1. Speed

- 1.1 The first words of an answer appear within 3 seconds, and the full answer within 10, for 95% of messages.
- 1.2 After a resume upload, progress shows within 2 seconds and job matches arrive within 30, for 95% of resumes. This is provisional until we measure the jobs portal.

## 2. Scale

- 2.1 The design target is 500 daily users, about 10 messages each, with 50 people chatting at once.
- 2.2 Load test with 50 users at once, using mocked Gemini and jobs portal responses with realistic delays. To pass: under 1% errors and no lost messages.
- 2.3 Chat history and dashboard lists load in pages.

## 3. Answer quality

- 3.1 An eval of at least 25 questions covers answerable, not in the Knowledge Base, follow-up and trick questions.
- 3.2 The launch target is at least 90% correct, with zero invented fees, dates, jobs or links. An invented fact of this kind is fixed before launch, whatever the score.
- 3.3 The real score is reported, including failures.

## 4. Reliability

- 4.1 User messages are saved before any AI call. Resume, ranking and sentiment work survives a restart.
- 4.2 Gemini and jobs portal calls have timeouts. Gemini errors are retried with backoff, then the user sees a friendly message.
- 4.3 The live link should open without a long wake-up delay during judging, through at least 7 January 2027.
- 4.4 There is no uptime promise. Database backups and automatic failover are left for a real production version.

## 5. Security and privacy

- 5.1 Secrets live only in environment variables.
- 5.2 API keys, the jobs portal link and resume text are never logged.
- 5.3 Resume and job text is treated as data, never as instructions.
- 5.4 Resumes are deleted automatically after 30 days (adjustable). Chats stay until the user deletes them.
- 5.5 The live app uses a paid-tier Gemini key, because Google may use free-tier content to improve its products. Until we have one, only made-up resumes are used.

## 6. Cost

- 6.1 The builder pays $0. Hosting, database and monitoring use free plans.
- 6.2 Gemini usage is paid for by the Alumnx credits.
- 6.3 The app stops AI calls at a daily spend cap, set to fit the credits received.

## 7. Devices and accessibility

- 7.1 Works in current Chrome, Safari, Edge and Firefox, on screens from 360 px wide.
- 7.2 Can be used with a keyboard, with readable contrast.
- 7.3 The full flow is tested in Chrome at desktop and mobile sizes, with a quick check in the others.

## 8. Monitoring

- 8.1 A health check, error logs, and a free uptime alert by email.

## 9. Code

- 9.1 Simple, readable code with small functions. Model names, prices and limits live in config.
- 9.2 One frontend, one backend codebase and one Postgres database.
