from agent_stack.evaluation import gym_config


def test_gym_uses_remote_agent_and_existing_verifier_without_model_server():
    native = gym_config("http://127.0.0.1:12345", 30)
    assert (
        native["remote_agent"]["responses_api_agents"]["remote_agent"]["agent_base_url"]
        == "http://127.0.0.1:12345"
    )
    assert "reasoning_gym" in native["reasoning"]["resources_servers"]
    assert all("responses_api_models" not in value for value in native.values())
