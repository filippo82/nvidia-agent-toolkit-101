"""One-way offline conversion of the two retired toolkit configuration formats."""

from pathlib import Path

import yaml

from agent_stack.config import check_bundle_schema, read_yaml, resolve


def known(mapping, fields, section):
    if not isinstance(mapping, dict) or set(mapping) - set(fields.split()):
        raise ValueError(f"Unsupported legacy {section} settings. Translate them manually.")


def convert(old, examples):
    version = old.get("schema_version", 1)
    if version not in (1, 2) or (version == 2) != (old.get("deployment") is not None):
        raise ValueError("Expected schema 1 or schema 2 with a deployment section")
    known(
        old,
        "schema_version project hermes deployment openshell switchyard evaluation pricing native",
        "root",
    )
    if old.get("native"):
        raise ValueError("Translate legacy native overrides manually before migration")
    shell = old.get("openshell", {})
    known(shell, "version data_directory", "OpenShell")
    native = read_yaml(examples / "nemoclaw.yaml.example")
    toolkit = read_yaml(examples / "toolkit.yaml.example")
    project = old.get("project", "agent-toolkit-101")
    native["metadata"]["name"] = project if version == 2 else project + "-nc"
    hermes = old["hermes"]
    known(
        hermes,
        "sandbox_name api_port max_turns enabled_toolsets source "
        "relay_version switchyard_plugin_version",
        "Hermes",
    )
    if version == 2:
        if shell.get("version", "0.1.10") != "0.1.10" or "data_directory" in shell:
            raise ValueError("Use the OpenShell version bundled with NemoClaw")
        toolkit["hermes"] = {
            "source": hermes["source"],
            "relay_version": hermes.get("relay_version", "0.11.0"),
            "switchyard_plugin_version": hermes.get("switchyard_plugin_version", "0.3.2"),
        }
    else:
        print(
            "Compose migration uses current Hermes, plugin and OpenShell pins and a new project. "
            "Export and verify data separately. Daemon storage stays on the old host."
        )
    spec = native["spec"]
    deployment = old.get("deployment") or {}
    known(deployment, "engine socket gateway_port", "deployment")
    target = {"port": deployment.get("gateway_port", 17671)}
    if deployment.get("socket"):
        target["engine"] = deployment["socket"]
    spec["gateway"]["target"] = {deployment.get("engine", "docker"): target}
    sandbox = spec["sandboxes"].pop("toolkit-hermes")
    spec["sandboxes"][hermes.get("sandbox_name", "toolkit-hermes")] = sandbox
    sandbox["harness"]["runtime"]["max_turns"] = hermes.get("max_turns", 12)
    sandbox["harness"]["settings"]["interfaces"]["api"]["port"] = hermes.get("api_port", 8642)
    agent = sandbox["agent"]
    agent["tools"]["enabled"] = hermes.get("enabled_toolsets", ["terminal", "file"])
    agent["inference"]["routes"][0]["overrides"]["model"] = old["evaluation"]["conditions"][
        "routed"
    ]
    router = old["switchyard"].copy()
    clients = router.pop("llm_clients")
    if len(clients) != 1 or "client" in router:
        raise ValueError("Migration requires a single Switchyard client")
    alias, client = next(iter(clients.items()))
    known(client, "base_url format api_key_env", "inference client")
    provider = spec["inferenceProviders"]["hosted"]
    provider["endpoint"] = client["base_url"]
    provider["api"] = {"openai_chat": "openai-completions", "openai_responses": "openai-responses"}[
        client["format"]
    ]
    if client.get("api_key_env"):
        provider["credential"] = {"env": client["api_key_env"]}
    else:
        del provider["credential"], agent["auth"]
    toolkit.update(
        switchyard={"client": alias, **router}, evaluation=old["evaluation"], pricing=old["pricing"]
    )
    resolve(native, toolkit)
    check_bundle_schema(native)
    return native, toolkit


def migrate(source: Path, config: Path, companion: Path):
    if config.resolve() == companion.resolve():
        raise ValueError("Choose different Agent Config and toolkit files")
    for path in (config, companion):
        if path.exists() or path.is_symlink():
            raise ValueError(f"Refusing to overwrite {path}")
        if not path.parent.is_dir():
            raise ValueError(f"Missing directory {path.parent}")
    try:
        native, toolkit = convert(read_yaml(source), Path(__file__).resolve().parents[2])
    except (KeyError, AttributeError, TypeError, IndexError):
        raise ValueError(
            "Unsupported or incomplete legacy settings. Check the migration guide."
        ) from None
    created = []
    try:
        for path, data in ((config, native), (companion, toolkit)):
            with path.open("x") as output:
                created.append(path)
                yaml.safe_dump(data, output, sort_keys=False)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    print(f"Created {config} and {companion}. Review both files, then configure, build and plan.")
