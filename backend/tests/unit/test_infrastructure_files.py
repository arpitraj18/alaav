"""The table is described twice: in the SAM template (deployed) and in schema.py
(tests, simulator). These checks fail if the two drift apart, and catch
obvious mistakes in the workflow definition."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from alaav.store.schema import TTL_ATTRIBUTE, table_definition

INFRA = Path(__file__).resolve().parents[3] / "infra"


class _TemplateLoader(yaml.SafeLoader):
    """Reads CloudFormation YAML, keeping !Ref, !Sub and friends as plain values."""


def _ignore_tag(loader: yaml.Loader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_TemplateLoader.add_multi_constructor("!", _ignore_tag)


def _template() -> dict[str, Any]:
    return yaml.load((INFRA / "template.yaml").read_text(), Loader=_TemplateLoader)


def test_deployed_table_matches_the_schema_used_in_tests() -> None:
    deployed = _template()["Resources"]["Table"]["Properties"]
    local = table_definition("any")

    assert deployed["KeySchema"] == local["KeySchema"]
    assert deployed["AttributeDefinitions"] == local["AttributeDefinitions"]
    assert deployed["GlobalSecondaryIndexes"] == local["GlobalSecondaryIndexes"]
    assert deployed["TimeToLiveSpecification"]["AttributeName"] == TTL_ATTRIBUTE


def test_every_lambda_handler_exists() -> None:
    import importlib

    resources = _template()["Resources"]
    handlers = [
        r["Properties"]["Handler"]
        for r in resources.values()
        if r["Type"] == "AWS::Serverless::Function"
    ]
    assert len(handlers) == 3
    for handler in handlers:
        module_name, function_name = handler.rsplit(".", 1)
        assert callable(getattr(importlib.import_module(module_name), function_name))


def test_workflow_states_link_up() -> None:
    workflow = json.loads((INFRA / "case_workflow.asl.json").read_text())
    states = workflow["States"]
    assert workflow["StartAt"] in states
    for state in states.values():
        targets = [state.get("Next"), state.get("Default")]
        targets += [choice["Next"] for choice in state.get("Choices", [])]
        assert all(target in states for target in targets if target)


def test_stream_filter_is_valid_json_and_only_passes_live_cases() -> None:
    events = _template()["Resources"]["StreamFunction"]["Properties"]["Events"]
    pattern = json.loads(events["NewCase"]["Properties"]["FilterCriteria"]["Filters"][0]["Pattern"])
    assert pattern["eventName"] == ["INSERT"]
    assert pattern["dynamodb"]["NewImage"]["entity"] == {"S": ["case"]}
    assert pattern["dynamodb"]["NewImage"]["realm"] == {"S": ["live"]}
