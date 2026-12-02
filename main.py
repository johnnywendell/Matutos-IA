import argparse

from core.configuration import Configuration
from core import runtime
from interfaces.cli import confirm, notify
from interfaces.web_cli import WebCLI


def build_cli(options=None, *, configuration=None, agent_id=None, inspect=False):
    agent, web, environment, browser_state, memory, config, default = runtime.build_harness(
        options, configuration=configuration, agent_id=agent_id, inspect=inspect)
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
    cli.load_config = lambda: Configuration(config.paths, runtime.read_config if configuration is None else None)
    cli.rebuild = lambda candidate, alias: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories,
                           model=None if service else alias, resume=service.active if service else None),
        configuration=candidate, agent_id=agent_id)
    cli.switch_agent = lambda name: build_cli(
        argparse.Namespace(temporary=options.temporary, read_memories=options.read_memories, model=None, resume=None),
        configuration=config, agent_id=name)
    if not inspect and options is not None:
        cli.start(options.model, options.resume)
    return cli


def main():
    from interfaces.entrypoint import run

    return run("development")


if __name__ == "__main__":
    raise SystemExit(main())
