# Alumnx Jobs portal

What the portal's MCP server offers, as inspected on 29 December 2026. The personal link is a secret and is not recorded here.

Server `alumnx-jobs` 1.0.0, over streamable HTTP, protocol version 2024-11-05.

## Tools

| Tool | Inputs | Do we use it? |
| --- | --- | --- |
| `search_jobs_by_keyword` | `keyword` (required), `topN` (default 10) | Yes |
| `search_jobs_by_resume` | `resumeText` (required), `topN` (default 10) | Yes, from ticket 10 |
| `match_jobs` | `resumeText`, `topN` | No |
| `get_recent_jobs` | none | No |
| `get_alumni_jobs` | `collegeName`, `topN` (both optional) | No |
| `post_job` | job details | **Never.** It publishes a real job immediately |

The allowlist is in `backend/app/jobs_portal.py`, and `backend/tests/test_jobs.py` proves that every other tool is blocked.

## What comes back

Each search returns one block of text, not structured data.

Keyword search:

```
Here are jobs matching "AI Engineer":

1. **Senior AI Engineer (Microsoft Security)**
   Mode: hybrid | Location: India | Experience: 6+ yrs
   Apply: https://alumnx.com/jobs/46653489
```

Resume search, which adds the company and skills but leaves out the mode:

```
Here are jobs matching your resume's skills and experience:

1. **AI Automation Engineer** at DataBeat
   Experience: 0-3 yrs | Location: Hyderabad, India | India | Skills: Python, SQL, LangChain
   Apply: https://alumnx.com/jobs/7896e8d9
```

When nothing matches: `No active jobs found matching "...".`

## How it behaves

- **Keywords match as one exact phrase.** "React" finds jobs, but "react developer" and "React Bangalore" find none. So the planner picks short keywords, and our code filters by place and experience.
- A match can come from text we never see, such as the description. The reply then says the job "came up in a search for" the keyword, and does not claim more.
- Modes are office, hybrid and remote. Experience is "Fresher", "3-5 yrs" or "6+ yrs".
- Some senior jobs are listed as "Fresher", which looks like a default value. We rank those last for people who give their experience.
- A location can hold several places and repeats, such as "Pune, India | India". Both "Bengaluru" and "Bangalore" are used.
- Resume search returned jobs even for a resume about cooking and painting, so its results need our own ranking.
- A broad search returned 316 jobs in 0.13 seconds. A full job search, including connecting, took 0.3 to 0.9 seconds.
