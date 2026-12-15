# Security Policy

Local Dictation listens to your microphone and types into other apps, so security and privacy matter.

## Reporting a vulnerability

Please **do not** open a public issue. Use GitHub's **Security > Report a vulnerability** on this repository to send a private report. You will get a reply as soon as the maintainer can.

## Design promises

- No network calls except the one-time model downloads and installer steps.
- Audio and transcripts are not written to disk by default.
- The optional local assistant (`agent.py`) can only touch folders listed in `ALLOWED_ROOTS` in `config.py`, and asks before moving files.
