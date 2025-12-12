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

Debug logging:
  export CLAUDE_BASH_HOOK_DEBUG=1
  # Logs to ~/.claude/logs/bash-hook.log

Escape markers (skip wrapping):
  echo $(date) # no-wrap      → command runs unwrapped
  echo $(date) # bypass-hook  → same effect
  echo $(date) # skip-hook    → same effect

Version: 7 (2025-12-12)
License: MIT
Repository: https://github.com/smconner/claude-code-bash-hook
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# ============================================================================
# Configuration
# ============================================================================

# Escape markers - commands containing these are NOT wrapped
ESCAPE_MARKERS = [
    "# no-wrap",
    "# bypass-hook",
    "# skip-hook",
]

# Debug logging - enable with CLAUDE_BASH_HOOK_DEBUG=1
DEBUG_ENABLED = os.environ.get("CLAUDE_BASH_HOOK_DEBUG", "").lower() in ("1", "true", "yes")
LOG_FILE = Path.home() / ".claude" / "logs" / "bash-hook.log"

# Secret patterns for redaction in logs
SECRET_PATTERNS = [
    (re.compile(r'(api[_-]?key|apikey)[=:\s]+["\']?([a-zA-Z0-9_-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(token|bearer)[=:\s]+["\']?([a-zA-Z0-9_.-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(password|passwd|pwd)[=:\s]+["\']?([^\s"\']{8,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(secret|auth)[=:\s]+["\']?([a-zA-Z0-9_-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'sk-[a-zA-Z0-9]{20,}'), '[OPENAI_KEY_REDACTED]'),  # OpenAI API keys
    (re.compile(r'ghp_[a-zA-Z0-9]{36,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub PATs
    (re.compile(r'gho_[a-zA-Z0-9]{36,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub OAuth
    (re.compile(r'github_pat_[a-zA-Z0-9_]{22,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub fine-grained
]


# ============================================================================
# Logging
# ============================================================================

def redact_secrets(message: str) -> str:
    """Redact sensitive information from log messages."""
    result = message
    for pattern, replacement in SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def log_debug(message: str) -> None:
    """Write debug message to log file if debugging is enabled."""
    if not DEBUG_ENABLED:
        return

    try:
        # Ensure log directory exists
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

        # Redact secrets and format message
        safe_message = redact_secrets(message)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        log_line = f"[{timestamp}] {safe_message}\n"

        # Append to log file
        with open(LOG_FILE, "a") as f:
            f.write(log_line)
    except Exception:
        pass  # Never let logging break the hook


# ============================================================================
# Core Logic
# ============================================================================

def has_escape_marker(command: str) -> bool:
    """Check if command contains an escape marker to skip wrapping."""
    for marker in ESCAPE_MARKERS:
        if marker in command:
            return True
    return False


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
    """
    if '\n' not in command:
        return command

    # Don't add continuations if command has control structures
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

            if not in_quotes and next_is_whitespace and not prev_is_backslash:
                result.append(' \\')

        result.append(char)
        i += 1

    return ''.join(result)


def needs_wrapping(command: str) -> tuple[bool, str]:
    """Detect commands that might be mangled by preprocessing.

    Returns (should_wrap, reason) tuple.
    """
    stripped = command.strip()

    # Already wrapped - skip
    if stripped.startswith("bash -c ") or stripped.startswith("bash -c'"):
        return False, "already wrapped"

    # Has escape marker - skip
    if has_escape_marker(command):
        return False, "has escape marker"

    # 1. Command substitution $(...) outside single quotes
    in_single_quote = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "'" and (i == 0 or command[i-1] != '\\'):
            in_single_quote = not in_single_quote
        elif not in_single_quote and char == '$' and i + 1 < len(command) and command[i+1] == '(':
            return True, "has $() substitution"
        i += 1

    # 2. Multi-line commands (newlines get stripped/mangled)
    if '\n' in command:
        return True, "has newlines"

    # 3. Loops with pipes (variables silently cleared)
    if re.search(r'\b(for|while|until)\b.*\|', command):
        return True, "has loop with pipe"
    if re.search(r'\|.*\b(while|until)\b', command):
        return True, "has pipe into loop"

    # 4. Variable expansion before pipe (GitHub Issue #11225 - simple $VAR case)
    # Bug: echo $USER | cat returns empty without wrapping
    # Matches $VAR, ${VAR}, $1, $?, etc. BEFORE a pipe
    # Tradeoff: greedy .* may match more than needed, but false positives just
    # mean extra wrapping (harmless) vs false negatives (broken commands)
    if re.search(r'\$[A-Za-z_0-9{?@#*!$-].*\|', command):
        return True, "has variable before pipe"

    return False, "no problematic patterns"


def wrap_command(command: str) -> tuple[str, bool, str]:
    """Wrap command if needed. Returns (result, was_wrapped, reason)."""
    should_wrap, reason = needs_wrapping(command)

    if not should_wrap:
        log_debug(f"SKIP ({reason}): {command[:80]}...")
        return command, False, reason

    # Fix newline continuations (skip for heredocs)
    if '<<' in command:
        fixed = command
    else:
        fixed = fix_continuations(command)

    # Escape single quotes and wrap
    escaped = fixed.replace("'", "'\\''")
    wrapped = f"bash -c '{escaped}'"

    log_debug(f"WRAP ({reason}): {command[:60]}... → {wrapped[:60]}...")
    return wrapped, True, reason


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point - reads from stdin, outputs hook response."""
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        log_debug(f"ERROR: Failed to parse JSON input: {e}")
        sys.exit(1)

    tool_name = input_data.get("tool_name", "")
    command = input_data.get("tool_input", {}).get("command", "")

    # Only process Bash tool calls with a command
    if tool_name != "Bash":
        log_debug(f"SKIP: Not a Bash tool call (tool={tool_name})")
        sys.exit(0)

    if not command:
        log_debug("SKIP: Empty command")
        sys.exit(0)

    # Process the command
    result, was_wrapped, reason = wrap_command(command)

    if not was_wrapped:
        sys.exit(0)

    # Output the hook response
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"command": result}
        }
    }))
    sys.exit(0)


if __name__ == "__main__":
    main()
