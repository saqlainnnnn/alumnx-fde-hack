"""Finds jobs for users who have no resume, and writes the reply."""

import re
from dataclasses import replace
from itertools import chain, zip_longest

from app.jobs_portal import Job, PortalError, search_by_keywords
from app.planner import JobSearch

MOST_JOBS_SHOWN = 5
# The portal finds only exact phrases, so "React developer" finds nothing while "React" does.
GENERAL_ENDING = re.compile(r"\s+(developer|engineer|programmer)s?$", re.IGNORECASE)
# The portal uses both the old and new names of these cities.
SAME_PLACE = [
    {"bengaluru", "bangalore"},
    {"gurugram", "gurgaon"},
    {"mumbai", "bombay"},
    {"chennai", "madras"},
    {"delhi", "new delhi"},
]

# The portal lists some of these jobs as "Fresher", which can't be right.
SENIOR_TITLE = re.compile(
    r"\b(senior|sr|lead|staff|principal|head|director|manager)\b", re.IGNORECASE
)
UNKNOWN_EXPERIENCE_GAP = 100

UNAVAILABLE = (
    "Job search is unavailable right now, so I couldn't look for openings. Please try again in a "
    "few minutes. You can still ask me anything about Alumnx."
)
ASK_FOR_ROLE = (
    "Which role or skill should I search for? For example, "
    '"Python jobs in Bengaluru" or "data analyst jobs for freshers".'
)
NOT_PERSONALISED = (
    "These are general search results, not matched to your skills or experience. "
    "Attach your resume with the paperclip button to get jobs that fit you."
)


def search_terms(search: JobSearch) -> list[str]:
    if search.keywords:
        return search.keywords
    if search.location:
        return [search.location]
    if search.years_of_experience == 0:
        return ["fresher"]
    return []


def shorten(terms: list[str]) -> list[str]:
    return [GENERAL_ENDING.sub("", term) for term in terms]


def combine(first: Job, second: Job) -> Job:
    """The two kinds of search give different details about the same job."""
    return replace(
        first,
        mode=first.mode or second.mode,
        company=first.company or second.company,
        skills=first.skills or second.skills,
    )


def merge(results: list[list[Job]]) -> list[Job]:
    """Takes one job from each search in turn, and keeps each job once."""
    jobs = {}
    for job in chain.from_iterable(zip_longest(*results)):
        if job:
            known = jobs.get(job.link)
            jobs[job.link] = combine(known, job) if known else job
    return list(jobs.values())


def is_in(job: Job, place: str | None) -> bool:
    """The place can also be a way of working, such as remote."""
    if not place:
        return True
    names = {place.lower()}
    for group in SAME_PLACE:
        if names & group:
            names = group
    where = f"{job.mode} {job.location}".lower()
    return any(name in where for name in names)


def least_experience(job: Job) -> int | None:
    """None if the portal doesn't really say."""
    if job.experience == "Fresher" and SENIOR_TITLE.search(job.title):
        return None
    if job.experience == "Fresher":
        return 0
    years = re.match(r"\d+", job.experience)
    return int(years.group()) if years else None


def experience_gap(job: Job, years: int | None) -> int:
    least = least_experience(job)
    if years is None:
        return 0
    if least is None:
        return UNKNOWN_EXPERIENCE_GAP
    return abs(years - least)


def is_within_reach(job: Job, years: int | None) -> bool:
    least = least_experience(job)
    return years is None or least is None or least <= years


def matching_term(job: Job, terms: list[str]) -> str | None:
    """The first search term that appears in the title as whole words."""
    for term in terms:
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", job.title, re.IGNORECASE):
            return term
    return None


def rank(jobs: list[Job], terms: list[str], years: int | None) -> list[Job]:
    """Title matches come first, then the closest experience, then the portal's own order."""
    return sorted(
        jobs, key=lambda job: (matching_term(job, terms) is None, experience_gap(job, years))
    )


def write_location(job: Job) -> str:
    """The portal can repeat itself, as in "Pune, India | India | India"."""
    places = list(dict.fromkeys(job.location.split(" | ")))
    kept = []
    for place in places:
        is_repeated = any(place != other and place in other for other in places)
        if not is_repeated:
            kept.append(place)
    return " / ".join(kept)


def write_place(job: Job) -> str:
    location = write_location(job)
    if not job.mode or location.lower().startswith(job.mode.lower()):
        return location
    return f"{job.mode.capitalize()}, {location}"


def explain(job: Job, terms: list[str]) -> str:
    term = matching_term(job, terms)
    if term:
        return f'the title matches "{term}"'
    return f"it came up in a search for {' or '.join(terms)}"


def write_job(number: int, job: Job, reason: str) -> str:
    company = f" at {job.company}" if job.company else ""
    return (
        f"{number}. {job.title}{company}\n"
        f"{write_place(job)}. Experience: {job.experience}\n"
        f"Why: {reason}\n"
        f"{job.link}"
    )


def describe_search(search: JobSearch) -> str:
    text = " or ".join(search.keywords) or "any role"
    if search.location:
        text += f", {search.location}"
    if search.years_of_experience is not None:
        years = search.years_of_experience
        text += f", {years} years of experience" if years else ", freshers"
    return text


def write_reply(search: JobSearch, terms: list[str], jobs: list[Job]) -> str:
    wanted = describe_search(search)
    if not jobs:
        return f"I found no openings on the Alumnx Jobs portal for: {wanted}. Try another role."
    years = search.years_of_experience
    fitting = [job for job in jobs if is_in(job, search.location) and is_within_reach(job, years)]
    if fitting:
        opening = f"Here are openings from the Alumnx Jobs portal for: {wanted}."
    else:
        opening = f"No opening fits all of this: {wanted}. These are the closest I found."
    shown = rank(fitting or jobs, terms, years)[:MOST_JOBS_SHOWN]
    entries = [
        write_job(number, job, explain(job, terms)) for number, job in enumerate(shown, start=1)
    ]
    return "\n\n".join([opening, *entries, NOT_PERSONALISED])


async def find_jobs(search: JobSearch | None) -> str:
    terms = search_terms(search) if search else []
    if not terms:
        return ASK_FOR_ROLE
    try:
        jobs = merge(await search_by_keywords(terms))
        if not jobs and shorten(terms) != terms:
            terms = shorten(terms)
            jobs = merge(await search_by_keywords(terms))
    except PortalError:
        return UNAVAILABLE
    return write_reply(search, terms, jobs)
