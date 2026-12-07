from tools import sie_guard, validate_edit_path


def test_protected_test_paths_are_blocked():
    allowed, reason = validate_edit_path("tests/test_example.py")
    assert not allowed
    assert "Protected" in reason


def test_path_traversal_is_blocked():
    allowed, _ = validate_edit_path("../outside.py")
    assert not allowed


def test_non_python_files_are_blocked():
    allowed, _ = validate_edit_path("src/config.yaml")
    assert not allowed


def test_new_dangerous_operation_is_blocked():
    allowed, reason = sie_guard(
        "src/example.py",
        "def run():\n    return 1",
        "def run():\n    os.system('echo unsafe')\n    return 1",
    )
    assert not allowed
    assert "dangerous" in reason


def test_valid_python_patch_passes_deterministic_guard():
    allowed, _ = sie_guard(
        "src/example.py",
        "def run():\n    return 1",
        "def run() -> int:\n    return 1",
    )
    assert allowed
