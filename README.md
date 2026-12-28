<h1 align="center">TrueRepo</h1>

<p align="center">
  <b>Is this GitHub project the original?</b><br>
  TrueRepo finds repositories that look like it and shows you the evidence.
</p>

<p align="center">
  <a href="https://github.com/ehabesdev/truerepo/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/ehabesdev/truerepo/actions/workflows/tests.yml/badge.svg"></a>
  <a href="pyproject.toml"><img alt="Python 3.10 or newer" src="https://img.shields.io/badge/python-3.10%2B-3776ab"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-2ea44f"></a>
  <a href="https://hits.sh/github.com/ehabesdev/truerepo/"><img alt="Views of this page" src="https://hits.sh/github.com/ehabesdev/truerepo.svg?label=views&amp;color=3776ab"></a>
</p>

<p align="center"><b>English</b> · <a href="README.tr.md">Türkçe</a></p>

<p align="center">
  <img src="docs/check.gif" width="820" alt="A terminal runs truerepo check for a project. TrueRepo finds a repository with the same name that has 3 source files instead of 480, no files or history in common with the project, and its own download.">
  <br>
  <sub>Real output for made-up repositories. The wait is shortened.</sub>
</p>

Popular projects attract repositories with the same name. Most are ordinary copies or
namesakes. A few contain almost no code, yet offer their own download. Lookalikes of known
software have also been used to
[spread malware](https://arcticwolf.com/resources/blog/fake-github-repositories-deliver-boryptgrab-lineage-infostealer/).
TrueRepo puts the facts side by side, so you can tell them apart before you run anything.

In late December 2026 TrueRepo [checked](docs/accuracy.md) the 100 most-starred projects created
since 26 November:

- 82 had been copied by at least one other repository, in whole or in part. Forks are not counted.
- For 20, such a copy offered its own download, but did not name the original as its source in the
  README or the description.
- 5 had an almost empty lookalike with the same name and its own download.

## Quick start

You need Python 3.10 or newer and git 2.34 or newer. There are no other dependencies.

```sh
pip install git+https://github.com/ehabesdev/truerepo
truerepo check owner/name
```

Name the project you are unsure about. The output starts with the facts about it. If similar
projects are older and have more stars, up to three of their names come before the results: one
of them may be the original.

A check takes a few minutes, for very large or much-copied projects up to ten. Add `--json` to
get all facts as JSON.

If your shell does not find `truerepo`, run `python -m truerepo`. If pip answers
`externally-managed-environment`, as on Debian, Ubuntu or with Homebrew, use
[pipx](https://pipx.pypa.io/stable/) instead:
`pipx install git+https://github.com/ehabesdev/truerepo`.

TrueRepo is not on PyPI. If you find a package with this name there, it is not ours.

### Search the code as well

Some copies have a new name, a new README and a new history. TrueRepo can find some of them by
words in their code, but GitHub only lets you search code if you are signed in. So [create a
token](https://github.com/settings/personal-access-tokens/new), which needs no permissions, and
set it in the same terminal before you start TrueRepo. On Linux and macOS:

```sh
export GITHUB_TOKEN=github_pat_...
```

In PowerShell:

```powershell
$env:GITHUB_TOKEN = "github_pat_..."
```

TrueRepo sends the token to GitHub's API and nowhere else. Without a token it leaves this search
out and says so.

## What it compares

- **Files:** identical contents, also in older versions, and matching file names
- **History:** shared commits, the oldest commit, and old tags with a different history
- **README:** shared text, new download and contact links, and links to the checked project
- **Licence files:** whether they name the checked project or its copyright holder
- **Creation date:** set by GitHub, but only a clue, because projects move and old
  repositories get reused

<p align="center">
  <img src="docs/copy.gif" width="820" alt="A terminal runs truerepo check for a project that offers its own download. TrueRepo names another project that is older and has more stars. 470 files are identical, and by commit date the other project had them first.">
  <br>
  <sub>Another made-up example: here the checked project is the copy.</sub>
</p>

TrueRepo never runs code from a repository, never opens a download and contacts only GitHub.

## What you get

Every similar repository goes into one group, the most important group first. The output uses
longer titles and calls the project you named "the checked project".

| Group | Meaning |
|---|---|
| Few source files, own download | Same name and its own download, but five source files or fewer |
| Copy with a new download | Adds a download link, but no link to the checked project |
| Credited copy with a new download | Adds a download link and names the checked project |
| Order unclear | Shares content, but is older or has more stars: the checked project may be the copy |
| Copy | Shares files, history or README text; no download link of its own was recognised |
| Could not be judged | The facts are mixed or could not be read, and the output says why |
| Few or no files in common | Similar name or topic, but it can still be a heavily edited copy |

Some results may come from an older project, and not from the one you checked. TrueRepo marks
them and lists them last in their group. There are two cases:

- Every shared commit is also in another result, which is older than the checked project and has
  more stars. Of several such results, the one with the most shared commits is used.
- No commit is shared, but every identical file is also in another result, which is older than
  the checked project and, by commit dates, had most of these files before it.

A result in "Order unclear" may be the original itself. So it is only marked if that other
result has more stars than it has.

A result is not an accusation. Copying is often allowed, and forks, ports and namesakes are
normal. Look at the evidence before you judge. If a repository looks harmful, do not run
its download, and
[report it to GitHub](https://docs.github.com/en/communities/maintaining-your-safety-on-github/reporting-abuse-or-spam).

## Check many projects at once

```sh
truerepo scan --since 2026-11-26 --limit 100 --out data
```

This checks the 100 most-starred projects created since that day and writes `report.md` and
`report.json`. It also shows when lookalikes of different projects share a contact link,
README text or commit titles. That is how the scan of 26 December connected its five almost
empty lookalikes: each one resembles a different project, but all five have the same 11 commit
titles, in which only the project name changes. Four of them also share README text and link to
the same Telegram contact.

<p align="center">
  <img src="docs/scan.gif" width="820" alt="TrueRepo scans four projects and writes a report. A table in it counts the repositories in each group. Below, the report shows that three almost empty lookalikes of three different projects offer their own download and link to the same contact.">
  <br>
  <sub>A made-up scan of four projects. The wait is shortened.</sub>
</p>

Checking 100 projects takes three to four hours. You can stop at any time: the same command
continues where it left off. After a finished scan it only reads again what the report lists as
"Not fully read", so choose another `--out` folder for a new scan. If the scan ran without a
token, set one and run the same command again: it adds the search by code.

With a `GITHUB_TOKEN`, GitHub allows thirty searches a minute instead of ten, but still only ten
code searches.

## Limits and accuracy

- TrueRepo reads at most 300 results per search, and GitHub's search does not return
  everything. "Nothing found" is not proof.
- TrueRepo finds candidates by name, by sentences of the description and README, by commits they
  share with the project, by words in the code if a token is set and, for a little-known
  project, by the links in its README. A copy that kept none of these is missed, and so is its
  original if you name such a copy.
- An older project with more stars is not always the original. It can also be a library that the
  checked project contains, a collection that took files from it, or a project that was started
  from the same template. The number of identical files and the dates tell you more.
- Code that was edited a lot is often not recognised as a copy.
- Credit in words alone is not recognised. A README that says "a fork of X" without a link or
  `owner/name` counts as having no link to X.
- An almost empty lookalike only gets its own group if the project you check has at least 50
  source files and more than 20 times as many as the lookalike. Otherwise, look at the output of
  `--json`.
- TrueRepo cannot say whether a download is safe, because it never opens one.
- Repositories that GitHub marks as forks are left out of the results, because GitHub already
  shows where they come from.
- Some projects, such as VS Code, have too much history to read all of it. Only their newest
  version and, if GitHub lists them, their older READMEs are compared, and their commits are not
  searched for. If this happens to the project you name, `truerepo check` says so below the
  results.
- On a slow connection the same can happen to any repository, because TrueRepo stops a download
  that stalls or takes more than three minutes. It reports such a repository as "Not fully read"
  and reads it again the next time.
- On macOS, long histories are only read in part, because git's memory cannot be limited
  there.

How often is it right? [A test on 151 pairs](docs/accuracy.md) shows the numbers, the method
and the weak points.

## Contributing

Did TrueRepo miss a lookalike or get something wrong? Open an issue with the command, the
repository and what you expected. Please stick to the facts and do not accuse anyone.

To run the tests:

```sh
git clone https://github.com/ehabesdev/truerepo
cd truerepo
pip install -e .
python -m unittest discover -s tests -t .
```

## Licence

[MIT](LICENSE)
