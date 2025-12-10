#!/usr/bin/env python3
"""
Claude Code Bash Hook - Fix preprocessing bugs

A PreToolUse hook that wraps problematic bash commands in `bash -c '...'`
to bypass Claude Code's preprocessing bugs.

Fixes:
  - Command substitution $(...) - GitHub Issue #11225
  - Multi-line commands (newlines) - GitHub Issue #11182
  - Loops with pipes (for/while + |) - GitHub Issue #8318
  - For-loop variable expansion - GitHub Issue #10014

Installation:
  1. Save to ~/.claude/hooks/fix-bash-substitution.py
  2. chmod +x ~/.claude/hooks/fix-bash-substitution.py
  3. Add to ~/.claude/settings.json:
     {
       "hooks": {
         "PreToolUse": [{
           "matcher": "Bash",
           "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/fix-bash-substitution.py"}]
         }]
       }
     }
  4. Restart Claude Code session

Version: 5 (2025-12-11)
License: MIT
Repository: https://github.com/YOUR_USERNAME/claude-code-bash-hook
"""

import json
import re
import sys


def has_control_structures(command: str) -> bool:
    """Check if command contains bash control structures.

    If control structures are present, we should NOT add continuations
    because the newlines are intentional statement separators, not
    broken continuations.
    """
    control_patterns = [
        r'\bif\b.*\bthen\b',      # if...then
        r'\bfor\b.*\bdo\b',       # for...do
        r'\bwhile\b.*\bdo\b',     # while...do
        r'\buntil\b.*\bdo\b',     # until...do
        r'\bcase\b.*\bin\b',      # case...in
        r'\bfunction\b',          # function definition
        r'^\s*\w+\s*\(\)\s*\{',   # func() { definition
    ]

    for pattern in control_patterns:
        if re.search(pattern, command, re.MULTILINE):
            return True
    return False


def fix_continuations(command: str) -> str:
    """Convert raw newlines to backslash continuations for bash -c wrapping.

    QUOTE-AWARE: Only adds continuations OUTSIDE quoted strings.
    This prevents breaking commands like: python3 -c "for i in range(3):\\n    print(i)"

    CONTROL-STRUCTURE-AWARE: Skips continuation-fixing entirely for scripts
    with control structures (if/then, for/do, while/do, case/in).
    These have intentional newlines that should NOT be joined.

    Problem: 'bash -c "cmd\\n  -H ..."' treats each line as separate command.
    Solution: Add backslash before newlines followed by whitespace,
              but ONLY for simple multi-line commands without control structures.

    Examples:
        'curl\\n    -H ...'           -> 'curl \\\\\\n    -H ...'  (continuation added)
        'python3 -c "\\nprint(1)\\n"' -> unchanged (newlines inside quotes)
        'echo a\\necho b'             -> unchanged (no leading whitespace)
        'for i in 1 2 3; do\\n...'    -> unchanged (control structure)
    """
    if '\n' not in command:
        return command

    # Don't add continuations if command has control structures
    # The newlines are intentional statement separators
    if has_control_structures(command):
        return command

    result = []
    in_single_quote = False
    in_double_quote = False
    i = 0

    while i < len(command):
        char = command[i]

        # Track quote state (respecting escapes)
        if char == "'" and not in_double_quote:
            if i == 0 or command[i-1] != '\\':
                in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            if i == 0 or command[i-1] != '\\':
                in_double_quote = not in_double_quote

        # Handle newlines - only add continuation if outside quotes
        if char == '\n':
            in_quotes = in_single_quote or in_double_quote
            next_is_whitespace = (i + 1 < len(command) and command[i + 1] in ' \t')
            prev_is_backslash = (i > 0 and command[i-1] == '\\')

            # Add backslash continuation only if:
            # 1. Outside quotes
            # 2. Followed by whitespace (continuation pattern)
            # 3. Not already escaped
            if not in_quotes and next_is_whitespace and not prev_is_backslash:
                result.append(' \\')

        result.append(char)
        i += 1

    return ''.join(result)


def needs_wrapping(command: str) -> bool:
    """Detect commands that might be mangled by preprocessing.

    Returns True if the command contains patterns known to be broken
    by Claude Code's preprocessing:
      1. Command substitution $(...) outside single quotes
      2. Newlines (multi-line commands)
      3. Loops with pipes (for/while/until ... |)
    """
    stripped = command.strip()

    # Already wrapped - skip
    if stripped.startswith("bash -c ") or stripped.startswith("bash -c'"):
        return False

    # 1. Command substitution $(...) outside single quotes
    in_single_quote = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "'" and (i == 0 or command[i-1] != '\\'):
            in_single_quote = not in_single_quote
        elif not in_single_quote and char == '$' and i + 1 < len(command) and command[i+1] == '(':
            return True
        i += 1

    # 2. Multi-line commands (newlines get stripped/mangled)
    if '\n' in command:
        return True

    # 3. Loops with pipes (variables silently cleared)
    # Match: loop...| (pipe inside loop) OR |...loop (pipe into loop)
    if re.search(r'\b(for|while|until)\b.*\|', command):
        return True
    if re.search(r'\|.*\b(while|until)\b', command):
        return True

    return False


def main():
    """Main entry point - reads from stdin, outputs hook response."""
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(1)

    command = input_data.get("tool_input", {}).get("command", "")

    # Only process Bash tool calls with a command
    if input_data.get("tool_name") != "Bash" or not command:
        sys.exit(0)

    # Check if wrapping is needed
    if not needs_wrapping(command):
        sys.exit(0)

    # Fix newline continuations (skip for heredocs - they handle newlines correctly)
    if '<<' in command:
        fixed = command  # Heredocs don't need continuation fixes
    else:
        fixed = fix_continuations(command)

    # Escape single quotes and wrap
    escaped = fixed.replace("'", "'\\''")
    wrapped = f"bash -c '{escaped}'"

    # Output the hook response
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"command": wrapped}
        }
    }))
    sys.exit(0)


if __name__ == "__main__":
    main()
