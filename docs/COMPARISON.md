# 🔬 Claude Code Bash Hook Comparison

**v5 Python (Quote Escaping) vs Go (Base64 Encoding)**

> A comprehensive analysis of two approaches to fixing Claude Code's bash preprocessing bugs.
>
> Tested: December 11, 2025

---

## 📋 Executive Summary

| Metric | v5 Python | Go base64 | Winner |
|--------|:---------:|:---------:|:------:|
| **Correctness** | 66/66 (100%) | 64/66 (97%) | 🏆 v5 |
| **Execution Speed** | +0.2ms avg | +2.4ms avg | 🏆 v5 |
| **Character Overhead** | +50 chars | +550 chars | 🏆 v5 |
| **Wrapping Speed** | 86.9 µs | 7.0 µs | 🏆 Go |
| **Simplicity** | ~180 lines | ~75 lines | 🏆 Go |

**Bottom line:** Both hooks successfully fix Claude Code's preprocessing bugs. The v5 Python hook has **perfect correctness** and **lower runtime overhead**, while the Go hook is **simpler** and **faster to process**.

---

## 🏗️ Architectural Comparison

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           v5 PYTHON HOOK                                    │
├─────────────────────────────────────────────────────────────────────────────┤
│  Input: echo $(date)                                                        │
│                                                                             │
│  1. Detect: Has $()? → YES                                                  │
│  2. Fix continuations (if needed)                                           │
│  3. Escape: ' → '\''                                                        │
│  4. Wrap: bash -c 'echo $(date)'                                            │
│                                                                             │
│  Philosophy: Selective wrapping + repair broken continuations               │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│                             GO HOOK (base64)                                │
├─────────────────────────────────────────────────────────────────────────────┤
│  Input: echo $(date)                                                        │
│                                                                             │
│  1. Detect: Is it empty or already wrapped? → NO                            │
│  2. Encode: base64("echo $(date)") → "ZWNobyAkKGRhdGUp"                     │
│  3. Wrap: bash -c "$(echo 'ZWNobyAkKGRhdGUp' | base64 -d)"                  │
│                                                                             │
│  Philosophy: Wrap everything, let base64 handle all edge cases              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Key Design Differences

| Aspect | v5 Python | Go base64 |
|--------|-----------|-----------|
| **Trigger** | Only wraps commands with `$()`, newlines, or loop+pipe | Wraps **ALL** commands |
| **Encoding** | Quote escaping (`'` → `'\''`) | Base64 encoding |
| **Continuation Repair** | ✅ Adds missing `\` backslashes | ❌ Preserves as-is |
| **Runtime Cost** | Single `bash -c` | Subshell + pipe + `base64 -d` |

---

## ✅ Correctness Testing

### Test Suites

| Suite | Tests | Description |
|-------|:-----:|-------------|
| Base Tests | 26 | Core patterns from GitHub issues |
| Execution Tests | 16 | Real command execution validation |
| Adversarial Tests | 24 | Edge cases: quotes, unicode, escapes |
| **Total** | **66** | |

### Results

```
╔═══════════════════════════════════════════════════════════════════╗
║                    CORRECTNESS RESULTS                            ║
╠═══════════════════════════════════════════════════════════════════╣
║  Test Suite          │  v5 Python       │  Go base64              ║
╠══════════════════════╪══════════════════╪═════════════════════════╣
║  Base Tests (26)     │  26/26 (100%) ✓  │  25/26 (96.2%)          ║
║  Execution (16)      │  16/16 (100%) ✓  │  15/16 (93.8%)          ║
║  Adversarial (24)    │  24/24 (100%) ✓  │  24/24 (100%) ✓         ║
╠══════════════════════╪══════════════════╪═════════════════════════╣
║  TOTAL               │  66/66 (100%) 🏆 │  64/66 (97.0%)          ║
╚══════════════════════╧══════════════════╧═════════════════════════╝
```

### Go Hook Failures

Both failures stem from the **same root cause** — broken line continuations:

```bash
# Original command (Claude Code stripped the backslashes):
echo start
    -H 'Accept: application/json'
    -H 'Authorization: Bearer token'
    https://api.example.com

# v5 Python output (PASS):
# Adds backslash continuations → single echo command
echo start \
    -H 'Accept: application/json' \
    -H 'Authorization: Bearer token' \
    https://api.example.com

# Go base64 output (FAIL):
# Preserves newlines → bash interprets as 4 separate commands
start                           # ← echo outputs this
bash: -H: command not found     # ← "-H" is not a command
bash: -H: command not found
bash: https://...: No such file or directory
```

**Why this matters:** This is a real failure mode when Claude generates multi-line `curl` or similar commands. Claude Code's preprocessing strips the `\` continuations, leaving broken syntax that needs **repair**, not just preservation.

---

## ⚡ Performance Testing

### Wrapping Speed (Hook Processing Time)

*How long does each hook take to process a command? (1000 iterations)*

```
┌────────────────────┬─────────────────┬─────────────────┬────────────┐
│ Command            │ v5 Python       │ Go base64       │ Ratio      │
├────────────────────┼─────────────────┼─────────────────┼────────────┤
│ simple_echo        │      1.94 µs    │      0.61 µs    │    3.2x    │
│ simple_ls          │      1.94 µs    │      0.63 µs    │    3.1x    │
│ subst_simple       │      0.93 µs    │      0.65 µs    │    1.4x    │
│ subst_pipe         │      1.35 µs    │      0.70 µs    │    1.9x    │
│ loop_pipe          │      3.87 µs    │      0.69 µs    │    5.6x    │
│ multiline          │     14.21 µs    │      0.69 µs    │   20.5x    │
│ large (500 char)   │     59.45 µs    │      1.69 µs    │   35.2x    │
├────────────────────┼─────────────────┼─────────────────┼────────────┤
│ TOTAL              │     86.90 µs    │      7.03 µs    │   12.4x 🏆 │
└────────────────────┴─────────────────┴─────────────────┴────────────┘
```

**Winner: Go** — Base64 encoding is ~12x faster than quote-aware escaping with regex detection.

### Execution Overhead (Runtime Cost)

*How much slower is the wrapped command vs raw execution? (10 iterations)*

```
┌────────────────────┬────────────┬────────────┬────────────┬────────────┐
│ Command            │ Raw        │ v5 Python  │ Go base64  │ Δ Winner   │
├────────────────────┼────────────┼────────────┼────────────┼────────────┤
│ echo_simple        │   1.04 ms  │   0.95 ms  │   2.94 ms  │ v5 by 2ms  │
│ subst              │   1.75 ms  │   2.57 ms  │   4.54 ms  │ v5 by 2ms  │
│ loop               │   1.24 ms  │   1.20 ms  │   3.66 ms  │ v5 by 2.5ms│
├────────────────────┼────────────┼────────────┼────────────┼────────────┤
│ Average Overhead   │    —       │  +0.23 ms  │  +2.37 ms  │ v5 🏆      │
└────────────────────┴────────────┴────────────┴────────────┴────────────┘
```

**Winner: v5 Python** — The Go hook's `$(echo '...' | base64 -d)` subshell adds ~2ms per command.

### Character Overhead

*How many extra characters does wrapping add?*

```
┌────────────────────┬──────────┬───────────────────┬───────────────────┐
│ Command            │ Original │ v5 Python         │ Go base64         │
├────────────────────┼──────────┼───────────────────┼───────────────────┤
│ simple_echo        │    10    │ No wrap (0)       │ +38 chars         │
│ simple_ls          │    11    │ No wrap (0)       │ +37 chars         │
│ simple_date        │    14    │ No wrap (0)       │ +38 chars         │
│ subst_simple       │    16    │ +10 chars         │ +40 chars         │
│ subst_pipe         │    50    │ +10 chars         │ +50 chars         │
│ loop_pipe          │    40    │ +10 chars         │ +48 chars         │
│ multiline          │    30    │ +10 chars         │ +42 chars         │
│ complex            │    58    │ +10 chars         │ +54 chars         │
│ large (500 char)   │   505    │ No wrap (0)       │ +203 chars        │
├────────────────────┼──────────┼───────────────────┼───────────────────┤
│ TOTAL              │          │ +50 chars 🏆      │ +550 chars        │
│ Commands Wrapped   │          │ 5/9 (selective)   │ 9/9 (all)         │
└────────────────────┴──────────┴───────────────────┴───────────────────┘
```

**Winner: v5 Python** — Selective wrapping = 11x less character overhead.

---

## 🎯 Summary Table

```
╔═══════════════════════════════════════════════════════════════════════════════╗
║                         FINAL COMPARISON                                      ║
╠═══════════════════════════════════════════════════════════════════════════════╣
║                                                                               ║
║   METRIC                    │ v5 Python          │ Go base64                  ║
║  ───────────────────────────┼────────────────────┼──────────────────────────  ║
║   Correctness               │ 66/66 (100%) 🏆    │ 64/66 (97%)                ║
║   Continuation repair       │ ✅ Yes             │ ❌ No                      ║
║   Wrapping speed            │ 86.9 µs            │ 7.0 µs 🏆                  ║
║   Execution overhead        │ +0.2ms avg 🏆      │ +2.4ms avg                 ║
║   Character overhead        │ +50 chars 🏆       │ +550 chars                 ║
║   Selectivity               │ Smart (5/9)        │ Wrap all (9/9)             ║
║   Code complexity           │ ~180 lines         │ ~75 lines 🏆               ║
║   Config file support       │ ❌ No              │ ✅ Yes                     ║
║   Debug logging             │ ❌ No              │ ✅ Yes (w/ secret redact)  ║
║   Escape markers            │ ❌ No              │ ✅ Yes (# no-wrap)         ║
║                                                                               ║
╚═══════════════════════════════════════════════════════════════════════════════╝
```

---

## 💡 Conclusions

### When to use v5 Python:
- You need **100% correctness** including continuation repair
- You care about **execution speed** (~2ms savings per command)
- You want **minimal overhead** (selective wrapping)

### When to use Go base64:
- You prefer **simpler, more elegant code**
- You value **faster hook processing** (12x faster wrapping)
- You want **config file support** and debug logging
- You don't encounter broken continuation patterns

### Hybrid Opportunity

The ideal hook might combine both approaches:
- **Go's features**: Config file, debug logging, escape markers
- **v5's correctness**: Continuation repair for broken multi-line commands
- **v5's selectivity**: Only wrap what needs wrapping

---

## 🔗 References

- [Go Hook Repository](https://github.com/binaryphile/claude-code-bash-tool-hook)
- [GitHub Issue #11225](https://github.com/anthropics/claude-code/issues/11225) - Command substitution mangled
- [GitHub Issue #11182](https://github.com/anthropics/claude-code/issues/11182) - Newlines stripped
- [GitHub Issue #8318](https://github.com/anthropics/claude-code/issues/8318) - Loop variables cleared
- [GitHub Issue #10014](https://github.com/anthropics/claude-code/issues/10014) - For-loop issues

---

*Generated by comparing [fix-bash-substitution.py v5](https://github.com/anthropics/claude-code/issues/11225#issuecomment-2529344418) against [claude-code-bash-tool-hook](https://github.com/binaryphile/claude-code-bash-tool-hook)*
