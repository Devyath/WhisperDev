# Contributing to Local Dictation

Thanks for helping! Bug reports, docs fixes, ideas and code are all welcome. You do not need to be an expert.

## Ways to help

- **Report a bug** using the [bug report form](../../issues/new/choose). Include your Windows version, GPU, and the last lines of `data/dictation.log`.
- **Suggest a feature** with the feature request form.
- **Improve the docs.** If something confused you during install, that is a great first pull request.
- **Pick up an issue** labelled `good first issue` or `help wanted`. Comment on it first so nobody doubles up.

## Set up for development

You need Windows 10/11, Python 3.10-3.12 and git.

```bat
git clone https://github.com/Devyath/WhisperDev.git
cd WhisperDev
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
```

To run the full app, double-click `Install.bat` once (it downloads the models), then use `dictation_console.bat` to see live output.

## Making a change

1. Fork the repository and create a branch: `git checkout -b fix-short-description`
2. Make your change. Keep it focused: one fix or feature per pull request.
3. Add or update tests in `tests/` when you change `cleanup.py` or other logic. Cleanup rules are easy to test, see `tests/test_cleanup.py`.
4. Run `python -m pytest` and make sure it passes.
5. Update `README.md` and `CHANGELOG.md` if users will notice the change.
6. Open a pull request and fill in the template.

## Style

- Plain Python 3.10+, standard library where possible, short comments that explain **why**.
- Keep the project private and offline: do not add telemetry, cloud calls or anything that sends audio or text off the machine.
- Installer scripts (`scripts/*.ps1`) must work in Windows PowerShell 5.1 and stay ASCII-only.
- Be kind. See the [Code of Conduct](CODE_OF_CONDUCT.md).

## Good first ideas

- Add more spoken commands in `cleanup.py` (with tests)
- Translate the README
- Test on different GPUs and report which models work well
- Packaging: a single `.exe` installer

Questions? Open an issue and ask.
