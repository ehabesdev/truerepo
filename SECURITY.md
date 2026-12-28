# Security policy

## Report a problem

Please do not open a public issue for a security problem in TrueRepo.
[Report it privately](https://github.com/ehabesdev/truerepo/security/advisories/new) instead.
Only the maintainer can read the report.

Say which version you use (`truerepo --version`), what happens and how to repeat it. Remove your
`GITHUB_TOKEN` from everything you send.

Problems are fixed in the newest version only.

## What counts

TrueRepo reads repositories that nobody has checked. It must never:

- run code from a repository, or open a download
- contact anything other than GitHub
- show, save or pass on your `GITHUB_TOKEN`
- write files outside its own temporary folder and the folder you choose with `--out`
- let the text of a repository control your terminal

If you can make it do one of these, please report it.

## Harmful repositories

If TrueRepo shows you a repository that looks harmful, that is not a security problem in
TrueRepo. Do not run its download, and
[report it to GitHub](https://docs.github.com/en/communities/maintaining-your-safety-on-github/reporting-abuse-or-spam).
