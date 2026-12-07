import json

import pytest

from src.core import variables as v
from src.data import variables_repo as repo, scenarios_repo


def test_substitute_plain_json_and_missing():
    values = {"base": "https://x.test", "pw": 'a"b\\c', "n": 5, "empty": None}
    missing = set()
    assert v.substitute("{{base}}/login?n={{ n }}", values) == "https://x.test/login?n=5"
    assert v.substitute("input.value = {{json:pw}}", values) == 'input.value = "a\\"b\\\\c"'
    assert v.substitute("[{{empty}}]", values) == "[]"
    assert v.substitute("{{nope}} {{json:other}} {{ base }}", values, missing) == "{{nope}} {{json:other}} https://x.test"
    assert missing == {"nope", "other"}
    assert v.substitute("no braces", values) == "no braces" and v.substitute(None, values) is None
    assert v.substitute("{{ 1bad }} {{a b}}", values) == "{{ 1bad }} {{a b}}"  # not variable syntax


def test_resolve_step_only_runnable_fields_and_deep():
    step = {"js": "go('{{u}}')", "expected": "{{u}}", "wait_for_selector": "#{{id}}", "name": "{{u}}",
            "recorder_steps": [{"type": "change", "value": "{{u}}", "selectors": [["#{{id}}"]]}]}
    out = v.resolve_step(step, {"u": "U", "id": "q"})
    assert out["js"] == "go('U')" and out["expected"] == "U" and out["wait_for_selector"] == "#q"
    assert out["recorder_steps"] == [{"type": "change", "value": "U", "selectors": [["#q"]]}]
    assert out["name"] == "{{u}}" and step["js"] == "go('{{u}}')"  # copy, original untouched
    assert v.names_in("{{a}} {{json:b}} {{a}}") == {"a", "b"}


@pytest.mark.parametrize("name,ok", [("base_url", True), ("_x", True), ("a.b-c", True),
                                     ("1a", False), ("", False), ("a b", False)])
def test_names(name, ok):
    assert v.is_valid_name(name) is ok


def test_repo_roundtrip_default_and_resolution(project):
    assert repo.load(project) == {"default_group": None, "groups": []}
    stage = repo.new_group("Staging", [{"key": "base", "value": "https://stage", "enabled": True, "secret": False},
                                       {"key": "pw", "value": "s3", "enabled": True, "secret": True},
                                       {"key": "off", "value": "x", "enabled": False, "secret": False}])
    prod = repo.new_group("Prod", [{"key": "base", "value": "https://prod", "enabled": True}])
    repo.save(project, {"default_group": stage["id"], "groups": [stage, prod]})
    data = repo.load(project)
    assert [g["name"] for g in data["groups"]] == ["Staging", "Prod"] and data["default_group"] == stage["id"]

    g, values = repo.resolve(project, {})
    assert g["name"] == "Staging" and values == {"base": "https://stage", "pw": "s3"}
    assert repo.secret_names(g) == {"pw"}
    assert repo.resolve(project, {"variable_group": prod["id"]})[1] == {"base": "https://prod"}
    # --env by name (any case) or id wins over the scenario's choice
    assert repo.resolve(project, {"variable_group": stage["id"]}, env="prod")[0]["id"] == prod["id"]
    assert repo.resolve(project, {}, env=prod["id"])[0]["name"] == "Prod"
    # unknown --env / deleted group: falls through
    assert repo.resolve(project, {"variable_group": "gone"}, env="nope")[0]["name"] == "Staging"
    repo.save(project, {"default_group": None, "groups": [stage, prod]})
    assert repo.resolve(project, {}) == (None, {})


def test_repo_validation_and_cleanup(project):
    g = repo.new_group(" A ", [{"key": " x ", "value": "1"}, {"key": "", "value": ""}])
    repo.save(project, {"default_group": "missing", "groups": [g]})
    data = repo.load(project)
    assert data["groups"][0]["name"] == "A" and [x["key"] for x in data["groups"][0]["variables"]] == ["x"]
    assert data["default_group"] is None
    bad = {"groups": [repo.new_group("A", [{"key": "1x", "value": ""}, {"key": "y", "value": ""},
                                           {"key": "y", "value": ""}]),
                      repo.new_group("a"), repo.new_group(" ")]}
    codes = sorted(c for _g, _v, c in repo.validate(bad))
    assert codes == ["bad_name", "duplicate_group_name", "duplicate_name", "empty_group_name"]
    with pytest.raises(ValueError):
        repo.save(project, bad)


def test_broken_file_reads_as_empty(project):
    import os
    from src.data import projects_repo
    with open(os.path.join(projects_repo.project_dir(project), "variables.json"), "w") as f:
        f.write("{oops")
    assert repo.load(project)["groups"] == []


def test_scenario_variable_group(project):
    sid = scenarios_repo.create_scenario("s", [])
    scenarios_repo.set_variable_group(sid, "abc")
    assert scenarios_repo.get_scenario(sid)["variable_group"] == "abc"
    scenarios_repo.update_scenario(sid, "s2", [])
    assert scenarios_repo.get_scenario(sid)["variable_group"] == "abc"  # survives edits
    scenarios_repo.set_variable_group(sid, None)
    assert "variable_group" not in scenarios_repo.get_scenario(sid)
