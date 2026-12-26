# Security policy

Report vulnerabilities through [GitHub's private reporting form](https://github.com/MMumei/KeyPulse/security/advisories/new).
Please keep security reports out of public issues. Expect an initial reply
within a week.

Include the affected version, Windows version, steps to reproduce and the
impact. Use sample data if you need to share counts or snapshots.

## Scope

- Keyboard input and privacy in `hook.py`, including any way to persist typed
  text, input sequences or individual key event times.
- File handling in `storage.py`, including migration from older data folders,
  snapshot deletion and atomic writes.
- The Windows startup registry entry.
- The release build in `build.ps1` and `KeyPulseOnefile.spec`, including
  unintended files or code in the executable.

## Expected behaviour

KeyPulse uses a low-level Windows keyboard hook to count physical presses.
The [privacy section](README.md#privacy-and-local-files) lists the data it
keeps. The executable is unsigned and Windows may show a SmartScreen warning.
The hook and the absence of a signature alone are expected. Please report
any unexpected data collection or evidence that a binary was altered.
