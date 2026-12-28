# Contributing

Thank you for helping. Reports are as useful as code.

## Report something

- **A wrong or missing result, or an error:** [open an issue](https://github.com/ehabesdev/truerepo/issues/new/choose)
  and fill in the form.
- **A security problem in TrueRepo:** do not open an issue, see the [security policy](SECURITY.md).
- **A repository that looks harmful:** do not run its download, and
  [report it to GitHub](https://docs.github.com/en/communities/maintaining-your-safety-on-github/reporting-abuse-or-spam).

Issues are public. Stick to what can be seen in the repositories and do not accuse anyone:
a copy is often allowed.

## Change the code

For anything bigger than a small fix, please open an issue first, so that no work is wasted.

You need Python 3.10 or newer and git:

```sh
git clone https://github.com/ehabesdev/truerepo
cd truerepo
pip install -e .
python -m unittest discover -s tests -t .
```

The tests need no network. GitHub runs them for every pull request on Linux, Windows and macOS.

- TrueRepo uses only Python's standard library. Please add no dependencies.
- TrueRepo never runs code from a repository, never opens a download and contacts only GitHub.
  This must stay so.
- A fix or a new feature needs a test. Use made-up repositories in it, not real ones.
- `evidence.py`, `text.py` and `groups.py` hold the rules that sort the results. Their
  [accuracy was measured](docs/accuracy.md), so explain why a rule should change and show an
  example.
- `README.md` and `docs/accuracy.md` also exist in Turkish. If you cannot change the Turkish
  page, say so in the pull request.

Your contribution is published under the [MIT licence](LICENSE) of the project.
