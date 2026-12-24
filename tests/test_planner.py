"""Research planner.

Answers in fixtures/plans/ were recorded from a real model (scripts/record_plans.py) and are
only replayed here: the tests are free and check the code on real data.
"""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from research.clients.llm import LLMClient
from research.config import Settings
from research.errors import LLMError, TopicError
from research.schemas import ResearchPlan
from research.steps.plan import MAX_QUERIES, create_plan

FIXTURES = Path(__file__).parent / "fixtures" / "plans"

# Topic → region and words, at least one of which is in every question or its queries. This shows
# that the search for that question will not drift off topic.
TOPICS = {
    "technology": (["Европ"], ["AI", "ИИ"]),
    "economics": (["Польш"], ["зарплат", "wage", "płac"]),
    "education": (["мир"], ["math", "математик", "tutor", "репетитор"]),
    "healthcare": (["мир"], ["diabet", "диабет"]),
    "green_tech": (["ЕС", "Европейск"], ["hydrogen", "водород", "электролиз"]),
}


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def replay(*answers):
    """The real LLMClient, which receives prepared answers one by one."""
    queue = [json.dumps(answer, ensure_ascii=False) for answer in answers]
    requests = []

    def create(**request):
        requests.append(request)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=queue.pop(0))],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=10, output_tokens=10),
        )

    llm = LLMClient(Settings(), client=SimpleNamespace(messages=SimpleNamespace(create=create)))
    llm.requests = requests
    return llm


def plan_from(*answers):
    return create_plan("Тема", replay(*answers), "claude-sonnet-5-6")


@pytest.fixture
def answer():
    return deepcopy(load("technology")["answer"])


def assert_no_empty_values(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        assert value
        for item in value:
            assert_no_empty_values(item)
    else:
        assert value.strip()


@pytest.mark.parametrize("name", TOPICS)
def test_real_plans_are_complete_and_on_topic(name):
    recorded = load(name)
    llm = replay(recorded["answer"])
    plan = create_plan(recorded["topic"], llm, "claude-sonnet-5-6")
    data = json.loads(plan.model_dump_json())

    # Format: exactly the agreed fields, nothing empty. The exception is domains: an empty list
    # means "search the whole web".
    assert list(data) == [
        "research_topic", "scope", "research_questions", "search_queries",
        "preferred_source_types", "key_metrics", "potential_biases",
    ]
    assert list(data["scope"]) == ["geography", "time_period", "industry"]
    without_domains = [{k: v for k, v in query.items() if k != "domains"}
                       for query in data["search_queries"]]
    assert_no_empty_values(data | {"search_queries": without_domains})

    # Quantity: 5–10 questions, each has a query, at most 10 searches.
    ids = [question["id"] for question in data["research_questions"]]
    assert 5 <= len(ids) <= 10
    assert {query["question_id"] for query in data["search_queries"]} == set(ids)
    assert len(data["search_queries"]) <= MAX_QUERIES

    # Some searches go to the sites of original sources.
    assert 2 <= sum(1 for query in data["search_queries"] if query["domains"]) <= 4

    # Content: the scope and questions relate to the topic.
    places, words = TOPICS[name]
    assert any(place.lower() in data["scope"]["geography"].lower() for place in places)
    assert any(char.isdigit() for char in data["scope"]["time_period"])
    for question in data["research_questions"]:
        queries = [q["query"] for q in data["search_queries"] if q["question_id"] == question["id"]]
        content = " ".join([question["text"], *queries]).lower()
        assert any(word.lower() in content for word in words), content

    assert recorded["topic"] in llm.requests[0]["messages"][0]["content"]


@pytest.mark.parametrize("name, expected", [("too_broad", "широкая"), ("unclear", "непонятна")])
def test_bad_topic_is_returned_with_suggestions(name, expected):
    with pytest.raises(TopicError, match=expected) as caught:
        plan_from(load(name)["answer"])
    assert len(caught.value.suggestions) == 3


def break_scope(plan):
    plan["scope"]["geography"] = "  "


def break_metric(plan):
    plan["key_metrics"][0]["metric"] = ""


def break_list(plan):
    plan["potential_biases"] = []


def break_count(plan):
    plan["questions"] = plan["questions"][:4]


def break_duplicates(plan):
    plan["questions"][1]["text"] = plan["questions"][0]["text"].upper()


def break_queries(plan):
    plan["questions"][0]["queries"] = []


def break_missing_field(plan):
    del plan["scope"]["industry"]


@pytest.mark.parametrize(
    "damage",
    [break_scope, break_metric, break_list, break_count, break_duplicates, break_queries,
     break_missing_field],
)
def test_incomplete_json_is_asked_again_and_never_accepted(answer, damage):
    broken = deepcopy(answer)
    damage(broken["plan"])

    assert plan_from(broken, answer).research_questions  # the second attempt succeeds
    with pytest.raises(LLMError):
        plan_from(broken, broken)


def test_accepted_topic_without_a_plan_is_an_error(answer):
    answer["plan"] = None
    with pytest.raises(LLMError):
        plan_from(answer, answer)


def primary(query, *domains):
    return {"query": query, "domains": list(domains)}


@pytest.mark.parametrize("count, official, total", [(5, 4, 10), (7, 3, 10), (9, 2, 11), (10, 2, 12)])
def test_official_sites_come_first_within_the_limit(answer, count, official, total):
    question = answer["plan"]["questions"][0]
    answer["plan"]["questions"] = [
        question | {"text": f"Вопрос {i}", "queries": [f"a{i}", f"b{i}"],
                    "primary": primary(f"p{i}", "oecd.org")}
        for i in range(1, count + 1)
    ]
    queries = plan_from(answer).search_queries
    assert [bool(q.domains) for q in queries] == [True] * official + [False] * (total - official)
    # Every question still has an ordinary query.
    assert {q.question_id for q in queries if not q.domains} == {f"Q{i}" for i in range(1, count + 1)}


def test_domains_are_cleaned_and_useless_primary_search_is_dropped(answer):
    for question in answer["plan"]["questions"]:
        question["primary"] = None
    answer["plan"]["questions"][0]["primary"] = primary(
        "a", "https://www.OECD.org/data", "oecd.org", "не домен", "localhost", "ec.europa.eu"
    )
    answer["plan"]["questions"][1]["primary"] = primary("b", "сайт статистики")
    official = [q for q in plan_from(answer).search_queries if q.domains]
    assert [(q.query, q.domains) for q in official] == [("a", ["oecd.org", "ec.europa.eu"])]


def test_every_question_gets_a_query_before_anyone_gets_a_second(answer):
    question = answer["plan"]["questions"][0] | {"primary": None}
    answer["plan"]["questions"] = [
        question | {"text": f"Вопрос {i}", "queries": [f"a{i}", f"b{i}", "A1"]} for i in range(1, 8)
    ]
    queries = [(q.question_id, q.query) for q in plan_from(answer).search_queries]
    assert queries == [(f"Q{i}", f"a{i}") for i in range(1, 8)] + [
        ("Q1", "b1"), ("Q2", "b2"), ("Q3", "b3"),
    ]


def test_edited_plan_is_checked_too(answer):
    """Later the user will be able to edit the plan, so the format validates itself."""
    data = plan_from(answer).model_dump()
    data["search_queries"][0]["question_id"] = "Q99"
    with pytest.raises(ValidationError, match="несуществующий вопрос"):
        ResearchPlan(**data)
