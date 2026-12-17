import json

import pytest
import yaml
from pydantic import ValidationError

from agent_stack.config import Rate, Source, UniqueLoader, render


def test_source_must_be_immutable_and_secret_free():
    with pytest.raises(ValidationError):
        Source(repository="https://github.com/example/hermes.git", ref="main")
    with pytest.raises(ValidationError):
        Source(repository="https://token@github.com/example/hermes.git", ref="a" * 40)


def test_duplicate_keys_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        yaml.load("routing: 1\nrouting: 2", Loader=UniqueLoader)


def test_generated_contracts(config, tmp_path):
    out = render(config, tmp_path)
    hermes = yaml.safe_load((out / "settings/config.yaml").read_text())
    routes = hermes["gateway"]["platforms"]["api_server"]["model_routes"]
    assert routes["baseline"]["model"] == "showcase/baseline"
    assert routes["routed"]["model"] == "showcase/routed"
    approval = hermes["auxiliary"]["approval"]
    assert hermes["auxiliary"]["title_generation"]["model_upgrade_enabled"] is False
    assert approval["model"] == config.switchyard["targets"]["capable"]["id"]
    assert approval["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert approval["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False
    assert "approvals" not in hermes  # Preserve Hermes's native smart/manual approval policy.
    assert not (out / "providers").exists()
    assert not (out / "policy.yaml").exists()
    assert json.loads((out / "settings/pricing.json").read_text())["entries"] == []


def test_guardian_uses_baseline_target_with_custom_names(config, tmp_path):
    config.switchyard["targets"]["large"] = config.switchyard["targets"].pop("capable")
    config.switchyard["routes"]["baseline"]["target"] = "large"
    config.switchyard["routes"]["routed"]["capable_target"] = "large"
    out = render(config, tmp_path)
    hermes = yaml.safe_load((out / "settings/config.yaml").read_text())
    assert hermes["auxiliary"]["approval"]["model"] == config.switchyard["targets"]["large"]["id"]


def test_nonempty_pricing_catalog(config, tmp_path):
    target = next(iter(config.switchyard["targets"].values()))
    config.pricing.models[target["id"]] = Rate(input_per_million=1, output_per_million=2)
    out = render(config, tmp_path)
    entry = json.loads((out / "settings/pricing.json").read_text())["entries"][0]
    assert entry["provider"] == target["llm_client"]
    assert entry["prompt_cache"] == {"read_accounting": "included_in_prompt_tokens"}
    assert "provider" not in entry["rates"]
