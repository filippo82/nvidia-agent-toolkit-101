"""Validate the small deployment surface; leave routing validation to Switchyard."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import tomli_w
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Source(Strict):
    repository: str
    ref: str

    @field_validator("repository")
    @classmethod
    def repository_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("use an HTTPS repository URL without embedded credentials")
        return value

    @field_validator("ref")
    @classmethod
    def immutable_commit(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise ValueError("set the full 40-character repository commit")
        return value


class Hermes(Strict):
    source: Source
    relay_version: str = "0.11.0"
    switchyard_plugin_version: str = "0.4.0"
    sandbox_name: str = Field(default="toolkit-hermes", pattern=r"^[a-z][a-z0-9-]{0,50}$")
    api_port: int = Field(default=8642, ge=1024, le=65535)
    max_turns: int = Field(default=12, ge=1, le=100)
    enabled_toolsets: list[str] = Field(default_factory=lambda: ["terminal", "file"])

    @field_validator("relay_version", "switchyard_plugin_version")
    @classmethod
    def exact_version(cls, value: str) -> str:
        if not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise ValueError("use an exact release version")
        return value

    @model_validator(mode="after")
    def relay_floor(self) -> Hermes:
        if tuple(map(int, self.relay_version.split("."))) < (0, 11, 0):
            raise ValueError("the showcase requires Relay >=0.11.0")
        return self


class Evaluation(Strict):
    gym_repository: str = "https://github.com/NVIDIA-NeMo/Gym.git"
    gym_ref: str = Field(pattern=r"^[0-9a-f]{40}$")
    limit: int = Field(default=3, ge=1, le=20)
    timeout_seconds: int = Field(default=180, ge=10, le=1800)
    conditions: dict[str, str]


class Rate(Strict):
    provider: str | None = None
    input_per_million: float = Field(ge=0, allow_inf_nan=False)
    output_per_million: float = Field(ge=0, allow_inf_nan=False)
    cache_read_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cache_write_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class Pricing(Strict):
    as_of: str
    source: str
    models: dict[str, Rate] = Field(default_factory=dict)


class Deployment(Strict):
    engine: Literal["docker", "podman"] = "docker"
    socket: str | None = Field(default=None, pattern=r"^unix:///[^\s]+$")
    gateway_port: int = Field(default=17671, ge=1024, le=65535)


class StackConfig(Strict):
    document: dict = Field(exclude=True, repr=False)
    deployment: Deployment
    project: str = Field(default="agent-toolkit-101", pattern=r"^[a-z][a-z0-9-]{0,39}$")
    hermes: Hermes
    switchyard: dict[str, Any]
    evaluation: Evaluation
    pricing: Pricing


class UniqueLoader(yaml.SafeLoader):
    """Reject duplicate keys rather than silently changing a route or credential."""


def _mapping(loader: UniqueLoader, node: yaml.MappingNode) -> dict:
    pairs = loader.construct_pairs(node)
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate YAML key: {key}")
        result[key] = value
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read_yaml(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Missing {path}. Copy the matching .example or run agent-stack migrate.")
    try:
        data = yaml.load(path.read_text(), Loader=UniqueLoader)
    except (yaml.YAMLError, TypeError) as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise ValueError(f"Invalid YAML in {path}{where}") from None
    if not isinstance(data, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return data


def check_bundle_schema(document: dict, *, required=False):
    """Use the installed release's own schema. Basic offline setup needs no bundle."""
    binary = shutil.which("nemoclaw")
    if binary:
        schema = Path(binary).resolve().parents[1] / "schemas/nemoclaw-v1alpha1.schema.json"
        if schema.is_file():
            from jsonschema import Draft202012Validator

            validator = Draft202012Validator(json.loads(schema.read_text()))
            problem = next(validator.iter_errors(document), None)
            if problem:
                raise ValueError(
                    f"NemoClaw schema error at {problem.json_path} ({problem.validator}). "
                    "Check the installed schema and the Agent Config example."
                )
            return
    if required:
        raise ValueError("Install the complete NemoClaw bundle including its schemas directory")


def validate_policy(spec, sandbox):
    network = sandbox.get("network", {})
    choices = network.keys() & {"policyRef", "policy", "tier"}
    if len(choices) > 1 or (choices - {"tier"} and {"grants", "grantRefs"} & network.keys()):
        raise ValueError("Conflicting sandbox network policies or grants")
    policies = spec.get("policies", {})
    if "policyRef" in network and network["policyRef"] not in policies:
        raise ValueError("Undefined network.policyRef in spec.policies")
    for name in network.get("grantRefs", []):
        if name not in spec.get("grants", {}):
            raise ValueError("Undefined network.grantRefs entry")
    explicit = list(policies.values())
    if "policy" in network:
        explicit.append(network["policy"]["explicit"])
    for policy in explicit:
        if policy["version"] != 1 or not isinstance(policy["network_policies"], dict):
            raise ValueError("Expected explicit policy version 1 and network_policies mapping")
        for paths in ("read_only", "read_write"):
            values = policy.get("filesystem_policy", {}).get(paths, [])
            if not isinstance(values, list) or not all(
                isinstance(p, str) and p.startswith("/") for p in values
            ):
                raise ValueError(f"Expected absolute sandbox paths in filesystem_policy.{paths}")


def inference_client(provider):
    if {"api_key", "headers", "token", "authorization"} & provider.keys():
        raise ValueError("Use only credential.env for authentication")
    if provider["provider"] != "openai":
        raise ValueError("Fabric requires an OpenAI-compatible provider")
    fmt = {"openai-completions": "openai_chat", "openai-responses": "openai_responses"}[
        provider["api"]
    ]
    endpoint = provider["endpoint"]
    url = urlsplit(endpoint)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
    ):
        raise ValueError("Expected an HTTP(S) inference endpoint without credentials or query")
    client = {"format": fmt, "base_url": endpoint}
    if "credential" in provider:
        cred = provider["credential"]
        if (
            set(cred) != {"env"}
            or not re.fullmatch("[A-Z][A-Z0-9_]*", cred["env"])
            or url.scheme != "https"
        ):
            raise ValueError("Use HTTPS and credential.env for provider credentials")
        client["api_key_env"] = cred["env"]
    return client


def validate_routing(router, evaluation, model):
    routes = list(router["routes"].values())
    ids = [r["id"] for r in routes]
    conditions = evaluation.conditions
    if (
        len(set(ids)) != len(ids)
        or set(conditions) != {"baseline", "routed"}
        or not set(conditions.values()) <= set(ids)
    ):
        raise ValueError("Map baseline and routed to existing Switchyard route IDs with unique IDs")
    if model not in ids:
        raise ValueError("Agent model must name an existing Switchyard route ID")
    baseline = next(r for r in routes if r["id"] == conditions["baseline"])
    if baseline.get("target") not in router["targets"]:
        raise ValueError("A fixed baseline target is required for smart approvals")
    for target in router["targets"].values():
        if not target.get("id") or target["llm_client"] not in router["llm_clients"]:
            raise ValueError("Each Switchyard target needs a model ID and the configured client")
    for route in routes:
        for field in ("target", "capable_target", "efficient_target"):
            if field in route and route[field] not in router["targets"]:
                raise ValueError(f"Unknown Switchyard {field}")


def resolve(document: dict, toolkit: dict) -> StackConfig:
    """Project native settings into the small view used by the host and report manifests."""
    try:
        return _resolve(document, toolkit)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        field = f" ({exc.args[0]})" if isinstance(exc, KeyError) else ""
        raise ValueError(
            f"Missing or invalid configuration field{field}. Check both examples."
        ) from None


def _resolve(document, toolkit):
    if (
        document.get("apiVersion") != "nemoclaw.nvidia.com/v1alpha1"
        or document.get("kind") != "NemoClawConfig"
    ):
        raise ValueError(
            "Expected a NemoClaw Agent Config. Use agent-stack migrate --from OLD_FILE"
        )
    if set(toolkit) != {"hermes", "evaluation", "switchyard", "pricing"}:
        raise ValueError("toolkit.yaml requires exactly hermes, evaluation, switchyard and pricing")
    pins = toolkit["hermes"]
    if set(pins) != {"source", "relay_version", "switchyard_plugin_version"}:
        raise ValueError("toolkit.hermes only holds source and plugin build pins")
    if pins["source"] != {
        "repository": "https://github.com/NousResearch/hermes-agent.git",
        "ref": "3158e0779add50282a6fa69e16e4eb2a26a9a623",
    }:
        raise ValueError("Update the Fabric archive checksum with the pinned Hermes source")
    spec = document["spec"]
    gateway = spec["gateway"]
    if (
        gateway["management"] != "managed"
        or len(gateway["target"]) != 1
        or len(spec["sandboxes"]) != 1
    ):
        raise ValueError("Use a managed local gateway and one Hermes sandbox")
    driver, target = next(iter(gateway["target"].items()))
    name, sandbox = next(iter(spec["sandboxes"].items()))
    if len(name) > 19:
        raise ValueError("OpenShell sandbox name must be at most 19 characters")
    uuid.UUID(document["metadata"]["uid"])
    if not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[0-9a-f]{64}", sandbox["image"]["ref"]
    ):
        raise ValueError("Use a digest-pinned agent image or the example placeholder")
    validate_policy(spec, sandbox)
    harness = sandbox.get("harness")
    if harness is None:
        ref = sandbox["harnessRef"]
        harness = sandbox.get("harnesses", {}).get(ref) or spec["harnesses"][ref]
    agent = sandbox["agent"]
    if harness["kind"] != "nvidia.fabric.hermes" or agent["name"] != "main":
        raise ValueError("The toolkit requires the main Fabric Hermes agent")
    plugins = harness["relay"]["plugins"]["dynamic"]
    configs = [
        p["config"]
        for p in plugins
        if p["manifest"] == "/opt/nemo-relay/plugins/switchyard/relay-plugin.toml"
    ]
    if (
        len(configs) != 1
        or configs[0].get("switchyard_config_path") != "/etc/hermes/switchyard.toml"
        or "switchyard_config" in configs[0]
    ):
        raise ValueError("Activate one Switchyard plugin using /etc/hermes/switchyard.toml")
    settings = harness["settings"]
    entries = settings["plugins"]["external"]["entries"]
    if not all(entries[k]["enabled"] is True for k in ("stack-runtime", "stack-accounting")):
        raise ValueError("Enable the runtime and accounting plugins")
    routes = agent["inference"]["routes"]
    if len(routes) != 1:
        raise ValueError("Configure one inference route for embedded Switchyard")
    route = routes[0]
    ref = route["providerRef"]
    provider = sandbox.get("inferenceProviders", {}).get(ref) or spec["inferenceProviders"][ref]
    client = inference_client(provider)
    if ("api_key_env" in client) != (agent.get("auth", {}).get("method") == "api-key"):
        raise ValueError("Match agent auth.method to the provider credential")
    router = deepcopy(toolkit["switchyard"])
    alias = router.pop("client")
    if router.get("schema_version") != 1:
        raise ValueError("Use Switchyard schema_version 1")
    if "llm_clients" in router or not re.fullmatch("[a-z][a-z0-9_-]*", alias):
        raise ValueError("Use switchyard.client and declare the provider only in the Agent Config")
    router["llm_clients"] = {alias: client}
    evaluation = Evaluation.model_validate(toolkit["evaluation"])
    validate_routing(router, evaluation, route["overrides"]["model"])
    deployment = Deployment(
        engine=driver, socket=target.get("engine") or None, gateway_port=target.get("port") or 17681
    )
    hermes = Hermes(
        **pins,
        sandbox_name=name,
        api_port=settings["interfaces"]["api"]["port"],
        max_turns=harness["runtime"]["max_turns"],
        enabled_toolsets=agent["tools"]["enabled"],
    )
    if deployment.gateway_port == hermes.api_port:
        raise ValueError("Gateway and API ports must differ")
    return StackConfig(
        document=document,
        project=document["metadata"]["name"],
        deployment=deployment,
        hermes=hermes,
        switchyard=router,
        evaluation=evaluation,
        pricing=toolkit["pricing"],
    )


def load(path: Path, toolkit: Path | None = None) -> StackConfig:
    native = read_yaml(path)
    if "schema_version" in native:
        raise ValueError(f"Legacy config. Run agent-stack migrate --from {path}")
    return resolve(native, read_yaml(toolkit or path.with_name("toolkit.yaml")))


def runtime_dir(root: Path, config: StackConfig) -> Path:
    return root / ".runtime" / "nemoclaw" / config.project


def render(config: StackConfig, root: Path) -> Path:
    """Prepare the secret-free files consumed by the custom image and host tools."""
    from agent_stack.nemoclaw import configure

    out = runtime_dir(root, config)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    (root / "artifacts").mkdir(exist_ok=True)
    settings = out / "settings"
    settings.mkdir(exist_ok=True)
    router = deepcopy(config.switchyard)
    client = next(iter(router["llm_clients"].values()))
    if "api_key_env" in client:
        client["api_key_env"] = "OPENAI_API_KEY"
    try:
        text = tomli_w.dumps(router)
    except TypeError:
        raise ValueError("Switchyard settings must be representable in TOML") from None
    (settings / "switchyard.toml").write_text(text)
    first = next(iter(config.switchyard["llm_clients"].values()))
    hermes = {
        "platform_toolsets": {
            "api_server": config.hermes.enabled_toolsets,
            "cli": config.hermes.enabled_toolsets,
        },
        "terminal": {"backend": "local", "cwd": "/sandbox/work"},
        "memory": {"memory_enabled": False, "user_profile_enabled": False},
        "display": {"show_cost": True},
        "auxiliary": {"title_generation": {"model_upgrade_enabled": False}},
        "gateway": {
            "platforms": {
                "api_server": {
                    "max_concurrent_runs": 1,
                    "model_routes": {
                        alias: {"model": route, "provider": "custom", "base_url": first["base_url"]}
                        for alias, route in config.evaluation.conditions.items()
                    },
                }
            }
        },
    }
    baseline = next(
        route
        for route in config.switchyard["routes"].values()
        if route["id"] == config.evaluation.conditions["baseline"]
    )
    if target_name := baseline.get("target"):
        # Auxiliary calls go directly to their provider, outside Switchyard routing.
        # Inheriting showcase/baseline here makes the smart-approval guardian fail 404.
        target = config.switchyard["targets"][target_name]
        client = config.switchyard["llm_clients"][target["llm_client"]]
        approval = {
            "provider": "custom",
            "model": target["id"],
            "base_url": client["base_url"],
            "timeout": 30,
        }
        if urlsplit(client["base_url"]).hostname == "integrate.api.nvidia.com":
            approval["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        hermes["auxiliary"]["approval"] = approval
    (settings / "config.yaml").write_text(yaml.safe_dump(hermes, sort_keys=False))
    entries = [
        {
            "provider": rates.provider
            or next(
                (
                    target["llm_client"]
                    for target in config.switchyard["targets"].values()
                    if target["id"] == model
                ),
                "custom",
            ),
            "model_id": model,
            "currency": "USD",
            "unit": "per_token",
            "rates": rates.model_dump(exclude_none=True, exclude={"provider"}),
            "prompt_cache": {"read_accounting": "included_in_prompt_tokens"},
            "pricing_as_of": config.pricing.as_of,
            "pricing_source": config.pricing.source,
        }
        for model, rates in config.pricing.models.items()
    ]
    (settings / "pricing.json").write_text(
        json.dumps({"version": 1, "entries": entries}, indent=2) + "\n"
    )
    configure(config, root, out)
    (out / "config.json").write_text(config.model_dump_json(indent=2) + "\n")
    return out
