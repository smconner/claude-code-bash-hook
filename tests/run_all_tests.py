#!/usr/bin/env python3
"""
Comprehensive test runner for Claude Code Bash Hook.

Runs all test suites and reports results.

Usage:
    python3 tests/run_all_tests.py              # Run all tests
    python3 tests/run_all_tests.py --verbose    # Show details
    python3 tests/run_all_tests.py --quick      # Skip slow tests
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Add parent dir to path for importing hook
sys.path.insert(0, str(Path(__file__).parent.parent))

# ============================================================================
# Hook Logic (embedded for standalone testing)
# ============================================================================

def has_control_structures(command: str) -> bool:
    control_patterns = [
        r'\bif\b.*\bthen\b', r'\bfor\b.*\bdo\b', r'\bwhile\b.*\bdo\b',
        r'\buntil\b.*\bdo\b', r'\bcase\b.*\bin\b', r'\bfunction\b',
        r'^\s*\w+\s*\(\)\s*\{',
    ]
    for pattern in control_patterns:
        if re.search(pattern, command, re.MULTILINE):
            return True
    return False


def fix_continuations(command: str) -> str:
    if '\n' not in command:
        return command
    if has_control_structures(command):
        return command
    result = []
    in_single_quote = False
    in_double_quote = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "'" and not in_double_quote:
            if i == 0 or command[i-1] != '\\':
                in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            if i == 0 or command[i-1] != '\\':
                in_double_quote = not in_double_quote
        if char == '\n':
            in_quotes = in_single_quote or in_double_quote
            next_is_whitespace = (i + 1 < len(command) and command[i + 1] in ' \t')
            prev_is_backslash = (i > 0 and command[i-1] == '\\')
            if not in_quotes and next_is_whitespace and not prev_is_backslash:
                result.append(' \\')
        result.append(char)
        i += 1
    return ''.join(result)


def needs_wrapping(command: str) -> bool:
    stripped = command.strip()
    if stripped.startswith("bash -c ") or stripped.startswith("bash -c'"):
        return False
    in_single_quote = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "'" and (i == 0 or command[i-1] != '\\'):
            in_single_quote = not in_single_quote
        elif not in_single_quote and char == '$' and i + 1 < len(command) and command[i+1] == '(':
            return True
        i += 1
    if '\n' in command:
        return True
    if re.search(r'\b(for|while|until)\b.*\|', command):
        return True
    if re.search(r'\|.*\b(while|until)\b', command):
        return True
    return False


def wrap_command(command: str) -> str:
    if not needs_wrapping(command):
        return command
    if '<<' in command:
        fixed = command
    else:
        fixed = fix_continuations(command)
    escaped = fixed.replace("'", "'\\''")
    return f"bash -c '{escaped}'"


def run_cmd(cmd: str, timeout: int = 5) -> tuple:
    try:
        result = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, timeout=timeout)
        return (result.returncode == 0, result.stdout.strip(), result.stderr.strip())
    except subprocess.TimeoutExpired:
        return (False, "", "TIMEOUT")
    except Exception as e:
        return (False, "", str(e))


# ============================================================================
# Test Suites
# ============================================================================

def load_json_tests():
    """Load test cases from JSON file."""
    test_file = Path(__file__).parent / "test_cases.json"
    if not test_file.exists():
        return []
    with open(test_file) as f:
        data = json.load(f)
    return data.get("tests", [])


EXECUTION_TESTS = {
    "SUBST": [
        ("subst_echo_date", 'echo "Today is $(date +%A)"', lambda o: "Today is" in o),
        ("subst_nested", 'echo "Nested: $(echo $(echo hello))"', lambda o: o == "Nested: hello"),
        ("subst_tr_uppercase", 'result=$(echo "test" | tr a-z A-Z); echo "$result"', lambda o: o == "TEST"),
        ("subst_arithmetic", 'echo $((2+3))', lambda o: o == "5"),
    ],
    "LOOP": [
        ("loop_pipe_basic", 'for i in a b c; do echo "$i" | cat; done', lambda o: o == "a\nb\nc"),
        ("loop_pipe_all_items", 'for i in one two three; do echo "Item: $i" | cat; done', lambda o: "Item: one" in o and "Item: three" in o),
    ],
    "WHILE": [
        ("while_pipe", 'echo -e "a\\nb\\nc" | while read line; do echo "Got: $line"; done', lambda o: "Got: a" in o and "Got: c" in o),
    ],
    "MULTILINE": [
        ("multiline_for_loop", 'for i in 1 2 3\ndo\necho $i\ndone', lambda o: o == "1\n2\n3"),
        ("multiline_if", 'if true\nthen\necho yes\nfi', lambda o: o == "yes"),
        ("multiline_commands", 'echo "line1"\necho "line2"', lambda o: o == "line1\nline2"),
    ],
    "HEREDOC": [
        ("heredoc_simple", 'cat <<EOF\nhello\nworld\nEOF', lambda o: o == "hello\nworld"),
        ("heredoc_python", 'python3 <<EOF\nprint("hello")\nEOF', lambda o: o == "hello"),
    ],
    "REAL": [
        ("real_file_count", 'COUNT=$(ls /tmp 2>/dev/null | wc -l); echo "Files: $COUNT"', lambda o: "Files:" in o),
    ],
}

ADVERSARIAL_TESTS = {
    "QUOTES": [
        ("single_quote_in_cmd", "echo 'It'\\''s working'", "It's working"),
        ("double_quote_in_cmd", 'echo "Say \\"hello\\""', 'Say "hello"'),
        ("nested_quotes", """python3 -c 'print("hello")'""", "hello"),
    ],
    "UNICODE": [
        ("unicode_emoji", "echo '🎉'", "🎉"),
        ("unicode_cjk", "echo '你好世界'", "你好世界"),
    ],
    "SPECIAL": [
        ("pipe_chain", "echo hello | tr a-z A-Z | rev", "OLLEH"),
        ("process_sub", "diff <(echo a) <(echo a)", ""),
    ],
    "DANGEROUS": [
        ("semicolon_injection", "echo 'safe; echo INJECTED'", "safe; echo INJECTED"),
        ("backtick_literal", "echo '`whoami`'", "`whoami`"),
        ("dollar_paren_literal", "echo '$(whoami)'", "$(whoami)"),
    ],
    "EDGE": [
        ("empty_string", "echo ''", ""),
        ("very_long", "echo " + "A" * 500, "A" * 500),
    ],
}


def run_json_tests(verbose=False):
    """Run tests from JSON file."""
    tests = load_json_tests()
    if not tests:
        return 0, 0, []

    passed = 0
    failed = 0
    failures = []

    for test in tests:
        name = test["name"]
        cmd = test["cmd"]
        wrapped = wrap_command(cmd)
        ok, stdout, stderr = run_cmd(wrapped)

        if ok:
            passed += 1
            if verbose:
                print(f"  [PASS] {name}")
        else:
            failed += 1
            failures.append({"name": name, "stderr": stderr[:50]})
            if verbose:
                print(f"  [FAIL] {name}: {stderr[:50]}")

    return passed, failed, failures


def run_execution_tests(verbose=False):
    """Run execution tests."""
    passed = 0
    failed = 0
    failures = []

    for category, tests in EXECUTION_TESTS.items():
        if verbose:
            print(f"\n  --- {category} ---")
        for name, cmd, check in tests:
            wrapped = wrap_command(cmd)
            ok, stdout, stderr = run_cmd(wrapped)

            if ok and check(stdout):
                passed += 1
                if verbose:
                    print(f"  [PASS] {name}")
            else:
                failed += 1
                failures.append({"name": name, "stderr": stderr[:50] or stdout[:50]})
                if verbose:
                    print(f"  [FAIL] {name}")

    return passed, failed, failures


def run_adversarial_tests(verbose=False):
    """Run adversarial tests."""
    passed = 0
    failed = 0
    failures = []

    for category, tests in ADVERSARIAL_TESTS.items():
        if verbose:
            print(f"\n  --- {category} ---")
        for name, cmd, expected in tests:
            wrapped = wrap_command(cmd)
            ok, stdout, stderr = run_cmd(wrapped)

            if ok and (stdout == expected or expected in stdout):
                passed += 1
                if verbose:
                    print(f"  [PASS] {name}")
            else:
                failed += 1
                failures.append({"name": name, "expected": expected[:30], "got": stdout[:30]})
                if verbose:
                    print(f"  [FAIL] {name}")

    return passed, failed, failures


def main():
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    quick = "--quick" in sys.argv or "-q" in sys.argv

    print("=" * 70)
    print("CLAUDE CODE BASH HOOK - TEST SUITE")
    print("=" * 70)

    total_passed = 0
    total_failed = 0
    all_failures = []

    # JSON tests
    print("\n📋 JSON Test Cases")
    print("-" * 40)
    p, f, failures = run_json_tests(verbose)
    total_passed += p
    total_failed += f
    all_failures.extend(failures)
    print(f"Result: {p}/{p+f} passed")

    # Execution tests
    print("\n⚡ Execution Tests")
    print("-" * 40)
    p, f, failures = run_execution_tests(verbose)
    total_passed += p
    total_failed += f
    all_failures.extend(failures)
    print(f"Result: {p}/{p+f} passed")

    # Adversarial tests
    if not quick:
        print("\n🛡️ Adversarial Tests")
        print("-" * 40)
        p, f, failures = run_adversarial_tests(verbose)
        total_passed += p
        total_failed += f
        all_failures.extend(failures)
        print(f"Result: {p}/{p+f} passed")

    # Summary
    print("\n" + "=" * 70)
    rate = 100 * total_passed / (total_passed + total_failed) if (total_passed + total_failed) > 0 else 0
    status = "✅ ALL TESTS PASSED" if total_failed == 0 else "❌ SOME TESTS FAILED"
    print(f"TOTAL: {total_passed}/{total_passed + total_failed} ({rate:.1f}%) - {status}")
    print("=" * 70)

    if all_failures and not verbose:
        print("\nFailures (use --verbose for details):")
        for f in all_failures[:5]:
            print(f"  - {f['name']}")
        if len(all_failures) > 5:
            print(f"  ... and {len(all_failures) - 5} more")

    return 0 if total_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
