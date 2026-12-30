"""Checks the planner with real Gemini calls. Run: uv run python -m evals.run_planner"""

import asyncio
import os
import tomllib
from pathlib import Path
from uuid import uuid4

# Usage goes to the test database, so evals never show up on the dashboard.
os.environ["DATABASE_URL"] = "postgresql://postgres:local@127.0.0.1:5544/alumnx_test"

from app.database import create_tables, open_pool  # noqa: E402
from app.planner import request_plan  # noqa: E402
from app.usage import Call  # noqa: E402

CASES = tomllib.loads((Path(__file__).parent / "planner_cases.toml").read_text())["cases"]
# A free Gemini key allows 15 calls a minute.
SECONDS_BETWEEN_CALLS = 4.5


def find_problems(case: dict, plan) -> list[str]:
    problems = []
    if set(plan.tools) != set(case["tools"]):
        problems.append(f"tools {[tool.value for tool in plan.tools]}")
    if plan.category not in case["categories"]:
        problems.append(f"category {plan.category.value}")
    if "sections" in case:
        got = [section.value for section in (plan.kb_sections or [])]
        expected = case["sections"]
        if expected == [] and got:
            problems.append(f"unexpected sections {got}")
        elif expected and not any(section in got for section in expected):
            problems.append(f"sections {got}, expected one of {expected}")
    question = (plan.question_without_jobs or "").lower()
    if "keeps" in case and (case["keeps"] not in question or "jobs" in question):
        problems.append(f"question without jobs {plan.question_without_jobs!r}")
    problems += find_search_problems(case, plan.job_search)
    if "goal" in case:
        goals = " ".join(plan.goals or []).lower()
        if case["goal"].lower() not in goals or len(plan.goals or []) != 1:
            problems.append(f"goals {plan.goals}")
    elif plan.goals is not None and plan.goals != case.get("saved_goals", []):
        problems.append(f"unexpected goals {plan.goals}")
    return problems


def find_search_problems(case: dict, search) -> list[str]:
    wanted = case.get("search")
    if wanted is None:
        return [] if search is None else [f"unexpected search {search}"]
    if search is None:
        return ["no search"]
    problems = []
    keywords = [keyword.lower() for keyword in search.keywords]
    accepted = wanted["keywords"]
    if bool(keywords) != bool(accepted) or (accepted and keywords[0] not in accepted):
        problems.append(f"keywords {search.keywords}")
    if (search.location or "").lower() not in wanted.get("locations", [""]):
        problems.append(f"location {search.location}")
    if search.years_of_experience != wanted.get("years"):
        problems.append(f"years {search.years_of_experience}")
    return problems


async def check(pool, number: int, case: dict) -> list[str]:
    await asyncio.sleep(number * SECONDS_BETWEEN_CALLS)
    turns = [*case.get("earlier", []), ["user", case["message"]]]
    messages = [{"role": role, "content": content} for role, content in turns]
    call = Call(stage="planning", conversation_id=uuid4(), message_id=0)
    try:
        plan = await request_plan(pool, call, messages, case.get("saved_goals", []))
    except Exception as error:
        return [f"error {type(error).__name__}: {str(error)[:120]}"]
    return find_problems(case, plan)


async def main() -> None:
    pool = await open_pool()
    await create_tables(pool)
    checks = [check(pool, number, case) for number, case in enumerate(CASES)]
    results = await asyncio.gather(*checks)
    for case, problems in zip(CASES, results, strict=True):
        if problems:
            print(f"FAIL {case['message']!r}: {'; '.join(problems)}")
    passed = results.count([])
    print(f"{passed} of {len(CASES)} passed")
    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
