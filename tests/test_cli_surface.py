import argparse

from truemark.cli import build_parser


def leaf_commands(parser: argparse.ArgumentParser, prefix: str = "") -> list[str]:
    leaves: list[str] = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, subparser in action.choices.items():
                full = f"{prefix} {name}".strip()
                if any(isinstance(a, argparse._SubParsersAction) for a in subparser._actions):
                    leaves.extend(leaf_commands(subparser, full))
                else:
                    leaves.append(full)
    return leaves


def test_leaf_command_surface() -> None:
    leaves = leaf_commands(build_parser())
    assert len(leaves) == 1001
    for expected in (
        "init",
        "customer create",
        "job transition",
        "measurement record",
        "certificate issue",
        "invoice transition",
        "due",
        "summary",
        "audit",
    ):
        assert expected in leaves
