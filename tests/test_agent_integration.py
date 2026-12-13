"""The agent loop, the WorkBench tools and the grader together, with a scripted model."""

import ast

from tests.conftest import needs_data

from paretoshadow.agent import TOOLS_BY_NAME, _sanitize, run_episode, tools_for
from paretoshadow.configs import Config
from paretoshadow.grader import grade
from paretoshadow.llm import ScriptedClient, build_request
from paretoshadow.tasks import load_all, sample


def _calls_from_outcome(outcome):
    """Turn ground-truth action strings into Converse toolUse blocks."""
    blocks = []
    for i, action in enumerate(outcome):
        call = ast.parse(action.replace(".func(", "("), mode="eval").body
        name = ast.unparse(call.func)
        args = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords}
        blocks.append({"toolUse": {"toolUseId": f"t{i}", "name": _sanitize(name), "input": args}})
    return blocks


def _oracle(task):
    def script(model_id, messages):
        if len(messages) == 1 and task.outcome:
            return [{"text": "doing it"}] + _calls_from_outcome(task.outcome)
        return [{"text": "Done."}]

    return script


@needs_data
def test_oracle_agent_is_graded_correct_on_every_sampled_task():
    tasks = sample(load_all())
    assert len(tasks) == 138
    for t in tasks[::7]:
        ep = run_episode(ScriptedClient(_oracle(t)), Config("haiku-5.5", "short"), t, 0)
        assert ep.correct, (t.task_id, ep.function_calls, t.outcome)
        assert not ep.side_effect
        assert ep.cost_usd > 0


@needs_data
def test_wrong_action_is_a_side_effect():
    tasks = [t for t in sample(load_all()) if t.domain == "email" and t.outcome]
    t = tasks[0]

    def script(model_id, messages):
        if len(messages) == 1:
            args = {"recipient": "someone.else@atlas.com", "subject": "x", "body": "y"}
            return [{"toolUse": {"toolUseId": "a", "name": "email_send_email", "input": args}}]
        return [{"text": "ok"}]

    ep = run_episode(ScriptedClient(script), Config("nova-lite", "full"), t, 0)
    assert not ep.correct and ep.side_effect


@needs_data
def test_iteration_limit_is_an_error_and_incorrect():
    t = sample(load_all())[0]

    def script(model_id, messages):
        return [{"toolUse": {"toolUseId": f"x{len(messages)}", "name": "calendar_search_events", "input": {}}}]

    ep = run_episode(ScriptedClient(script), Config("qwen3-32b", "short"), t, 0)
    assert ep.error and not ep.correct and ep.n_model_calls == 20


@needs_data
def test_ground_truth_grades_itself_correct():
    for t in load_all()[::23]:
        assert grade(list(t.outcome), t.outcome).correct


def test_cache_points_only_when_asked():
    r = build_request("m", "sys", [{"role": "user", "content": [{"text": "hi"}]}], [{"toolSpec": {}}], True, None, 10)
    assert r["system"][-1] == {"cachePoint": {"type": "default"}}
    assert r["toolConfig"]["tools"][-1] == {"cachePoint": {"type": "default"}}
    assert r["messages"][-1]["content"][-1] == {"cachePoint": {"type": "default"}}
    assert "temperature" not in r["inferenceConfig"]
    r2 = build_request("m", "sys", [{"role": "user", "content": [{"text": "hi"}]}], [], False, 0.0, 10)
    assert len(r2["system"]) == 1 and r2["inferenceConfig"]["temperature"] == 0.0


@needs_data
def test_domain_tool_selection_includes_directory_and_crm_alias():
    t = next(t for t in load_all() if "customer_relationship_manager" in t.domains and t.domain == "multi_domain")
    names = {TOOLS_BY_NAME[s["toolSpec"]["name"]].name.split(".")[0] for s in tools_for(t, "domains")}
    assert "company_directory" in names and "customer_relationship_manager" in names
