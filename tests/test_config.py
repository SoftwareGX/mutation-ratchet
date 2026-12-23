import pytest

from mutation_ratchet.config import Mutation, SetupError, find_line, load, mutate

GOOD = """
[groups.a]
tests = ["tests"]
[[mutations]]
group = "a"
file = "m.py"
old = "x = 1"
new = "x = 2"
why = "reason"
"""


def mutation(old="return 1", new="return 2", after=None):
    return Mutation("a", "m.py", old, new, "reason", after)


def write(tmp_path, text):
    path = tmp_path / "mutations.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_reads_groups_and_mutations(tmp_path):
    config = load(write(tmp_path, GOOD))
    assert config.groups == {"a": ("tests",)}
    assert config.mutations[0].new == "x = 2"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "lists no mutations"),
        ("= broken", "not valid TOML"),
        (GOOD.replace('group = "a"', 'group = "b"'), "has no tests"),
        (GOOD.replace('why = "reason"', ""), "missing"),
        (GOOD.replace("x = 2", "x = 1"), "are the same"),
        (GOOD + GOOD[GOOD.index("[[") :], "identical"),
        ('allowed_survivors = ["0000000000"]\n' + GOOD, "unknown mutations"),
    ],
)
def test_load_refuses_a_broken_file(tmp_path, text, message):
    with pytest.raises(SetupError, match=message):
        load(write(tmp_path, text))


def test_mutate_keeps_indentation_and_line_ending():
    assert mutate(mutation(), "def f():\r\n    return 1\r\n") == "def f():\r\n    return 2\r\n"


def test_missing_line_is_an_error():
    with pytest.raises(SetupError, match="not found"):
        find_line(mutation(), ["return 3\n"])


def test_ambiguous_line_is_an_error():
    with pytest.raises(SetupError, match="occurs 2 times"):
        find_line(mutation(), ["return 1\n", "return 1\n"])


def test_after_chooses_the_next_match():
    lines = ["def f():\n", "    return 1\n", "def g():\n", "    return 1\n"]
    assert find_line(mutation(after="def g():"), lines) == 3


def test_after_must_be_unique():
    with pytest.raises(SetupError, match="'after' matches 2"):
        find_line(mutation(after="x"), ["x\n", "x\n", "return 1\n"])


def test_id_ignores_indentation_but_not_content():
    assert mutation(old="  return 1").id == mutation().id
    assert mutation(new="return 3").id != mutation().id
