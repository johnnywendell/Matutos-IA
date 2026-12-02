import argparse

from core.configuration import Configuration
from core import runtime
from interfaces.cli import confirm, notify
from interfaces.web_cli import WebCLI


def build_cli(options=None, *, configuration=None, agent_id=None, inspect=False, allow_unconfigured=False):
    agent, web, environment, browser_state, memory, config, default = runtime.build_harness(
        options, configuration=configuration, agent_id=agent_id, inspect=inspect, allow_unconfigured=allow_unconfigured)
    agent_id, service = agent.identity, agent.sessions
    profile = config.agents[agent_id]
    cli = WebCLI(agent, config.models, default, service, memory)
    cli.web = web
    cli.voice = None
    cli.presenter = notify
    cli.confirmer = confirm
    cli.environment, cli.browser_state = environment, browser_state
    cli.configuration, cli.agent_id = config, agent_id
    cli.generation = lambda model: config.apply_generation(profile, model)
    reader = runtime.read_config if configuration is None else None
    cli.load_config = lambda: Configuration(config.paths, reader)
    cli.rebuild = lambda candidate, alias: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories,
                           model=None if service else alias, resume=service.active if service else None),
        configuration=candidate, agent_id=agent_id, allow_unconfigured=allow_unconfigured)
    cli.switch_agent = lambda name: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories, model=None, resume=None),
        configuration=config, agent_id=name, allow_unconfigured=allow_unconfigured)
    if not inspect and options is not None:
        cli.start(options.model, options.resume)
    return cli


def main():
    from interfaces.entrypoint import run

    from core.paths import CODE

    return run("development" if (CODE / "config/settings.json").is_file() else "installed")


if __name__ == "__main__":
    raise SystemExit(main())
