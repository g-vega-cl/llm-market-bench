"""TDD suite for verifying complete removal of Contrarian Agent components."""


def test_config_has_no_contrarian_agent_id():

    import core.config as config

    assert not hasattr(config, "CONTRARIAN_AGENT_ID")


def test_models_has_no_contrarian_agent_response():

    import core.models as models

    assert not hasattr(models, "ContrarianAgentResponse")


def test_prompt_factory_has_no_contrarian_messages():

    from core.llm.prompt_factory import PromptFactory

    assert not hasattr(PromptFactory, "build_contrarian_messages")


def test_main_has_no_run_contrarian_analysis():

    import main

    assert not hasattr(main, "run_contrarian_analysis")
