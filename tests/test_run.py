"""Every test runs the real tool with real pytest against a small project."""

import re
import subprocess

import pytest

from mutation_ratchet.cli import main

CODE = "def grown_up(age):\n    return age >= 18\n"
STRONG = "from m import grown_up\ndef test():\n    assert grown_up(18) and not grown_up(17)\n"
WEAK = "from m import grown_up\ndef test():\n    assert grown_up(40) and not grown_up(3)\n"
CONFIG = """
modules = ["m"]
[groups.age]
tests = ["test_m.py"]
[[mutations]]
group = "age"
file = "m.py"
old = "return age >= 18"
new = "return age > 18"
why = "someone who is exactly 18"
"""


@pytest.fixture
def project(tmp_path):
    def build(test, config=CONFIG):
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        (tmp_path / "m.py").write_text(CODE, encoding="utf-8")
        (tmp_path / "test_m.py").write_text(test, encoding="utf-8")
        (tmp_path / "mutations.toml").write_text(config, encoding="utf-8")
        return ["--config", str(tmp_path / "mutations.toml")]

    return build


def test_strong_test_catches_the_mutant(project, capsys):
    assert main(project(STRONG)) == 0
    assert "1 of 1 caught" in capsys.readouterr().out


def test_weak_test_is_a_new_blind_spot(project, capsys):
    assert main(project(WEAK)) == 1
    assert "someone who is exactly 18" in capsys.readouterr().err


def test_known_blind_spot_is_allowed_and_must_leave_the_list(project, capsys):
    main(project(WEAK))
    key = re.search(r"SURVIVED (\w{10})", capsys.readouterr().out).group(1)
    config = f'allowed_survivors = ["{key}"]\n' + CONFIG
    assert main(project(WEAK, config)) == 0
    assert "remove from" not in capsys.readouterr().out
    assert main(project(STRONG, config)) == 0
    assert f"remove from allowed_survivors: {key}" in capsys.readouterr().out


def test_failing_tests_are_a_setup_error(project, capsys):
    assert main(project("def test():\n    assert False\n")) == 2
    assert "Control run" in capsys.readouterr().err


def test_a_mutant_pytest_cannot_judge_is_not_counted_as_caught(project, capsys):
    broken = CONFIG.replace("return age > 18", "return age >")
    assert main(project(STRONG, broken)) == 2
    assert "Unclear" in capsys.readouterr().err


def test_code_loaded_from_outside_the_copy_is_a_setup_error(project, capsys):
    assert main(project(STRONG, CONFIG.replace('["m"]', '["json"]'))) == 2
    assert "outside the copy" in capsys.readouterr().err


def test_the_working_tree_is_never_written(project, tmp_path):
    main(project(STRONG))
    assert (tmp_path / "m.py").read_text(encoding="utf-8") == CODE
    assert not (tmp_path / "__pycache__").exists()


def test_unknown_group_is_a_setup_error(project):
    assert main([*project(STRONG), "--group", "nope"]) == 2
