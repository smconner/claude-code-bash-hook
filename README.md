# Claude Code Bash Hook

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.6+](https://img.shields.io/badge/python-3.6+-blue.svg)](https://www.python.org/downloads/)
[![Tests: 65 passing](https://img.shields.io/badge/tests-65%20passing-brightgreen.svg)](#test-results)
[![Version: 6](https://img.shields.io/badge/version-6-blue.svg)](#changelog)

A PreToolUse hook that fixes Claude Code's bash preprocessing bugs by wrapping problematic commands in `bash -c '...'`.

## The Problem

Claude Code has preprocessing bugs that silently mangle bash commands:

| Bug | Example | Result |
|-----|---------|--------|
| [#11225](https://github.com/anthropics/claude-code/issues/11225) | `echo $(date)` | `$()` gets escaped/mangled |
| [#11182](https://github.com/anthropics/claude-code/issues/11182) | Multi-line commands | Newlines stripped |
| [#8318](https://github.com/anthropics/claude-code/issues/8318) | `for i in 1 2; do echo $i \| cat; done` | Loop variables cleared |
| [#10014](https://github.com/anthropics/claude-code/issues/10014) | For-loop variable expansion | Variables don't expand |

These bugs cause **silent failures** - commands appear to run but produce wrong output.

## The Solution

This hook intercepts bash commands before execution and wraps problematic ones:

```bash
# Before (broken):
result=$(echo "test" | tr a-z A-Z); echo "$result"

# After (works):
bash -c 'result=$(echo "test" | tr a-z A-Z); echo "$result"'
```

**Key features:**
- **Selective wrapping** - Only wraps commands that need it (not every command)
- **Continuation repair** - Fixes broken multi-line commands (adds missing `\` backslashes)
- **Escape markers** - Add `# no-wrap` to skip wrapping for specific commands
- **Debug logging** - Optional logging with automatic secret redaction
- **Zero token overhead** - Hooks run externally, don't consume context
- **65 tests passing** - Comprehensive test suite

## Installation

### 1. Download the hook

```bash
mkdir -p ~/.claude/hooks
curl -o ~/.claude/hooks/fix-bash-substitution.py \
  https://raw.githubusercontent.com/smconner/claude-code-bash-hook/main/fix-bash-substitution.py
chmod +x ~/.claude/hooks/fix-bash-substitution.py
```

### 2. Configure Claude Code

Add to `~/.claude/settings.json` (create if doesn't exist):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ~/.claude/hooks/fix-bash-substitution.py"
          }
        ]
      }
    ]
  }
}
```

Or use the `/hooks` command in Claude Code to add it interactively.

### 3. Restart Claude Code

```bash
# Exit and restart your Claude Code session
```

## How It Works

### Detection Logic

The hook wraps commands that match ANY of these patterns:

1. **Command substitution** `$(...)` outside single quotes
2. **Newlines** in the command (multi-line)
3. **Loops with pipes** (`for/while/until ... |`)
4. **Variable expansion before pipe** (`$VAR ... |`) - added in v7

```python
def needs_wrapping(command):
    # 1. Has $(...) outside single quotes?
    # 2. Has newlines?
    # 3. Has loop with pipe?
    # 4. Has variable before pipe?
    return any_match
```

### Wrapping Process

```
Input:  for i in 1 2 3; do echo $i | cat; done
         │
         ▼
┌─────────────────────────────────┐
│ 1. Detect: loop + pipe → WRAP  │
│ 2. Fix continuations (if any)  │
│ 3. Escape quotes: ' → '\''     │
│ 4. Wrap in bash -c '...'       │
└─────────────────────────────────┘
         │
         ▼
Output: bash -c 'for i in 1 2 3; do echo $i | cat; done'
```

### Continuation Repair (Unique Feature)

When Claude generates multi-line commands, preprocessing can strip the `\` backslashes:

```bash
# Claude generates:
curl https://api.example.com \
    -H 'Authorization: Bearer token' \
    -d '{"key": "value"}'

# After preprocessing (BROKEN):
curl https://api.example.com
    -H 'Authorization: Bearer token'
    -d '{"key": "value"}'

# This hook REPAIRS it:
curl https://api.example.com \
    -H 'Authorization: Bearer token' \
    -d '{"key": "value"}'
```

## Escape Markers (v6)

Skip wrapping for specific commands by adding an escape marker comment:

```bash
# These commands will NOT be wrapped:
echo $(date) # no-wrap
echo $(date) # bypass-hook
echo $(date) # skip-hook
```

Use this when wrapping causes issues with a specific command.

## Debug Logging (v6)

Enable debug logging to troubleshoot issues:

```bash
export CLAUDE_BASH_HOOK_DEBUG=1
```

Logs are written to `~/.claude/logs/bash-hook.log`:

```
[2025-12-11 06:20:39.119] WRAP (has $() substitution): echo $(date)... → bash -c 'echo $(date)'...
[2025-12-11 06:20:56.663] SKIP (has escape marker): echo $(date) # no-wrap...
[2025-12-11 06:20:56.691] SKIP (no problematic patterns): echo simple...
```

**Secret redaction:** Sensitive data (API keys, tokens, passwords) is automatically redacted in logs:

```
# Command with secret:
curl -H "Authorization: Bearer sk-abc123..."

# Log output (redacted):
[...] WRAP: curl -H "Authorization: Bearer=[REDACTED]...
```

## Test Results

```
╔════════════════════════════════════════════════════════════════╗
║                 TEST SUMMARY (v6)                              ║
╠════════════════════════════════════════════════════════════════╣
║  Test Suite                    │ Pass   │ Total  │ Rate       ║
╠────────────────────────────────┼────────┼────────┼────────────╣
║  Core patterns (JSON)          │   26   │   26   │ 100%       ║
║  Execution tests               │   13   │   13   │ 100%       ║
║  Adversarial tests             │   12   │   12   │ 100%       ║
║  Escape marker tests (v6)      │    5   │    5   │ 100%       ║
║  Secret redaction tests (v6)   │    9   │    9   │ 100%       ║
╠────────────────────────────────┼────────┼────────┼────────────╣
║  TOTAL                         │   65   │   65   │ 100%       ║
╚════════════════════════════════╧════════╧════════╧════════════╝
```

### Running Tests

```bash
# Run all tests
python3 tests/run_all_tests.py

# Run with verbose output
python3 tests/run_all_tests.py --verbose

# Quick run (skip slow tests)
python3 tests/run_all_tests.py --quick
```

## Comparison with Alternatives

See [docs/COMPARISON.md](docs/COMPARISON.md) for a detailed comparison with [binaryphile's Go hook](https://github.com/binaryphile/claude-code-bash-tool-hook).

**TL;DR:** Both hooks fix Claude Code's bash preprocessing bugs. Choose based on your priorities:

| Metric | This Hook (Python) | Go Hook (base64) |
|--------|:------------------:|:----------------:|
| Approach | Selective wrapping | Wrap everything |
| Robustness to pattern changes | Requires modification | Robust |
| Hook invocation | ~20ms | ~2ms |
| Code complexity | ~180 lines | ~75 lines |
| Escape markers | Yes | Yes |
| Debug logging | Yes | Yes |

## Troubleshooting

### Hook not running?

1. Check the path in `settings.json` matches your actual file location
2. Ensure the file is executable: `chmod +x ~/.claude/hooks/fix-bash-substitution.py`
3. Verify Python 3 is available: `python3 --version`

### Commands still failing?

1. Enable debug logging: `export CLAUDE_BASH_HOOK_DEBUG=1`
2. Check `~/.claude/logs/bash-hook.log` for details
3. Verify the command matches a wrapping pattern (`$()`, newlines, loop+pipe)
4. Try adding `# no-wrap` to isolate if the hook is the issue

### Need to skip wrapping?

Add an escape marker to the command:

```bash
some_complex_command # no-wrap
```

## Changelog

### v6 (2025-12-11)
- **NEW:** Escape markers (`# no-wrap`, `# bypass-hook`, `# skip-hook`)
- **NEW:** Debug logging with `CLAUDE_BASH_HOOK_DEBUG=1`
- **NEW:** Automatic secret redaction in logs (API keys, tokens, passwords)
- Inspired by [binaryphile's Go hook](https://github.com/binaryphile/claude-code-bash-tool-hook)

### v5 (2025-12-10)
- Control structure detection (skip continuation fixing for if/for/while)
- Fixed nested control structure handling

### v1-v4
- Initial release and iterative improvements

## Contributing

1. Fork the repository
2. Create a feature branch
3. Add tests for your changes
4. Ensure all tests pass: `python3 tests/run_all_tests.py`
5. Submit a pull request

## License

MIT License - see [LICENSE](LICENSE)

## Acknowledgments

- Inspired by [binaryphile's Go implementation](https://github.com/binaryphile/claude-code-bash-tool-hook)
- Thanks to everyone who reported bugs on the Claude Code GitHub issues

## Related Issues

- [#11225](https://github.com/anthropics/claude-code/issues/11225) - Command substitution mangled
- [#11182](https://github.com/anthropics/claude-code/issues/11182) - Newlines stripped
- [#8318](https://github.com/anthropics/claude-code/issues/8318) - Loop variables cleared
- [#10014](https://github.com/anthropics/claude-code/issues/10014) - For-loop issues
