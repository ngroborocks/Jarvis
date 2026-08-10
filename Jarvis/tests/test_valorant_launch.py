"""
Valorant launch path (TASK B1): an unquoted exe path with spaces must NOT be
truncated at the first space, and an unset VALORANT_LAUNCH must fail HONESTLY
(never emit a fake "Launched" on a stub). Run:  python -m tests.test_valorant_launch
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import launch, config, registry


def test_spaced_exe_path_not_truncated():
    argv = launch._split_command(
        r"C:\Riot Games\Riot Client\RiotClientServices.exe "
        r"--launch-product=valorant --launch-patchline=live")
    assert argv[0] == r"C:\Riot Games\Riot Client\RiotClientServices.exe", argv
    assert argv[1:] == ["--launch-product=valorant", "--launch-patchline=live"], argv
    print("ok  unquoted exe path with spaces stays whole (no 'C:\\Riot' truncation)")


def test_quoted_exe_path_unwrapped():
    argv = launch._split_command(r'"C:\Program Files\Foo Bar\app.exe" --x 1')
    assert argv[0] == r"C:\Program Files\Foo Bar\app.exe", argv
    assert argv[1:] == ["--x", "1"], argv
    print("ok  quoted exe path is unwrapped, args preserved")


def test_plain_command_still_splits():
    assert launch._split_command("notepad") == ["notepad"]
    assert launch._split_command("calc.exe") == ["calc.exe"]
    print("ok  ordinary commands still split normally")


def test_unset_valorant_launch_fails_honestly():
    saved = config.VALORANT_LAUNCH
    try:
        config.VALORANT_LAUNCH = ""               # simulate unset/commented .env
        try:
            launch._launch_valorant()
            assert False, "should have raised on unset VALORANT_LAUNCH"
        except registry.ToolError as e:
            msg = str(e).lower()
            assert "no valorant launch command configured" in msg, msg
            assert "valorant_launch" in msg, msg
            assert "launched" not in msg, "must NOT claim a launch happened"
    finally:
        config.VALORANT_LAUNCH = saved
    print("ok  unset VALORANT_LAUNCH -> honest failure, never a fake 'Launched'")


_TESTS = [
    test_spaced_exe_path_not_truncated,
    test_quoted_exe_path_unwrapped,
    test_plain_command_still_splits,
    test_unset_valorant_launch_fails_honestly,
]

if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} VALORANT-LAUNCH TESTS PASSED")
