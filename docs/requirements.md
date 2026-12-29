# Alumnx Agent: Functional Requirements

**Goal:** one WhatsApp-style chat that answers questions about Alumnx AI Labs and turns a resume into a short list of suitable jobs, plus a dashboard that shows the Alumnx team how it is going.

**Users**
- **Main user:** engineers exploring the AI FDE Accelerator or looking for AI jobs. Others can use the chat, but get no special features.
- **Admin:** the Alumnx team, who use the dashboard.

Items marked **(guide)** are required by the participant guide. The rest are our decisions.

## 1. Accounts

- 1.1 Users sign up and sign in with email and password before their first message.
- 1.2 A ready-made test login is provided for evaluators.
- 1.3 Users see only their own chats, resume and usage.
- 1.4 A notice at sign-up says the Alumnx team can read chats. It explains that resume files and extracted resume details are hidden from the team, but anything typed into a message is not.

## 2. Chat

- 2.1 The web chat looks and works like WhatsApp, on mobile and desktop, with a chat list and history. **(guide)**
- 2.2 Users can reopen and continue old chats. **(guide)**
- 2.3 The agent keeps context within a chat, so follow-up questions work. **(guide)**
- 2.4 A new chat remembers the user's resume profile and stated goals, and nothing else. Users can view and clear this.
- 2.5 One message can use more than one ability, such as "Which program suits my resume, and what jobs fit me now?"
- 2.6 The agent works in English. If someone writes in another language, it says so politely.
- 2.7 Users can delete a chat. Its messages are removed for good. Anonymous token and cost records stay, so dashboard totals remain correct.

## 3. Answers about Alumnx

- 3.1 Facts come only from the Knowledge Base, even where another document differs.
- 3.2 If the answer is not there, the agent says so and does not guess. **(guide)** For Alumnx questions, it also gives the contact details.
- 3.3 For unrelated questions, it declines politely and says what it can help with. Greetings and small talk are fine.
- 3.4 It can recommend a program, with a reason, using the Knowledge Base and the user's profile. It says when nothing is a clear fit, and never promises a job.
- 3.5 It knows today's date, so it does not describe past events as upcoming.

## 4. Resume

- 4.1 Users upload a PDF or DOCX in the chat. **(guide)** The type is checked, and the size limit is 5 MB (adjustable).
- 4.2 The agent extracts skills, experience and qualifications **(guide)** and shows a short summary. The original file is deleted once its text is extracted.
- 4.3 The job search starts automatically after an upload, unless the user's message asks for something else.
- 4.4 Each user has one active resume. A new upload replaces it.
- 4.5 Users can delete their resume. This removes the extracted text (and the file, if it is still being processed), the profile, the summary in the chat and the one-line job reasons. Job titles and links stay.
- 4.6 If a resume has no readable text, the agent asks for a text-based PDF or DOCX.

## 5. Job recommendations

- 5.1 Jobs come only from the Alumnx Jobs portal, using its two search tools. The agent never posts a job. **(guide)**
- 5.2 With a resume, results from both searches are combined, duplicates are removed, and jobs are ranked by skills, then experience level, then role and location preference.
- 5.3 A job is removed only when it is clearly unsuitable. Missing details do not count against it.
- 5.4 The agent shows up to 5 jobs, each with its title, a one-line reason and the exact link from the portal. The link is required. **(guide)**
- 5.5 If few jobs fit, it shows fewer. If none fit well, it says so and labels the closest options as weaker matches.
- 5.6 Without a resume, it runs a keyword search, labels the results as not personalised, and suggests uploading a resume.

## 6. Feedback and sentiment

- 6.1 Users can rate each reply Happy, Neutral or Not happy **(guide)**, and can change the rating.
- 6.2 If a conversation has no rating, the agent judges its sentiment. **(guide)**
- 6.3 Human Provided and AI Evaluated results are stored and shown separately. **(guide)** If a user rates later, the human rating is the one that counts.

## 7. Tokens and cost

- 7.1 Every AI call records input tokens, output tokens, estimated cost and stage. **(guide)**
- 7.2 Each reply has a small line showing tokens and cost. Tapping it shows the breakdown by stage.
- 7.3 The chat header shows the conversation total.

## 8. Dashboard (admin only)

- 8.1 **Overview:** users, conversations, messages and total cost, with a date filter.
- 8.2 **Questions:** breakdown by category **(guide)**, plus a list of questions the agent could not answer.
- 8.3 **Satisfaction:** Human Provided and AI Evaluated side by side, never combined. **(guide)**
- 8.4 **Usage:** tokens and cost by day and by stage. **(guide)**
- 8.5 **Conversations:** a list that opens into the full chat with its feedback, tokens and cost. Resume summaries and the reasons given for job matches are hidden. Resume files are never available.

Each message gets one main category: Programs & curriculum, Fees & plans, Dates & schedule, Placement & outcomes, Career advice, About Alumnx, Talent Hunt, Jobs & resume, Out of scope, or Other.

## 9. Limits and failures

- 9.1 Each user can send 30 messages and upload 5 resumes a day. The app stops AI calls at $20 a day. All three are adjustable.
- 9.2 At a limit, users see a clear message and can still read their history.
- 9.3 A user's message is never lost. If a reply fails, the chat explains it plainly and offers Retry.
- 9.4 If the jobs portal is down, the user is told and everything else keeps working.

## Not in this version

Real WhatsApp, voice, applying to jobs, job alerts, live human handover, payments or enrolment, password reset, and editing the Knowledge Base in the app.

## If time runs short

Cut in this order: the unanswered-questions list (8.2), the view and clear screen for memory (2.4), then mixed requests (2.5). Resume deletion, separate feedback sources and cost tracking are never cut.

## Still to confirm

- Which job fields the portal returns. This decides how much of 5.2 and 5.3 can be done by simple rules.
- The size of the Gemini credit, which may lower the $20 cap.
