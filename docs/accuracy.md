# How often is TrueRepo right?

[Türkçe](accuracy.tr.md)

AI agents judged 151 pairs from a scan of 100 projects. About 90% of the results that TrueRepo
listed were right (95% interval: 77% to 95%). The weak point is copies whose code was edited a
lot: TrueRepo often misses them.

After the test, two more searches were added to TrueRepo. For the same 100 projects they found
318 more results [by commits](#the-search-by-commits) and 399 more [by
code](#the-search-by-code). TrueRepo marks 175 of these 399, because their files may come from
an older project. Samples of the new results were judged as well. Only the group "Copy with a
new download" did worse than in the test: 26 of the 43 judged there were right. The other 17
name the project, its owner or its author, but in a way that TrueRepo does not count as credit.

## The test

On 26 December 2026 TrueRepo checked the 100 most-starred projects created since 26 November
2026. The searches returned 4,584 candidates, and TrueRepo listed 832 of them as similar.

Then 151 pairs of a project and a candidate were judged:

- all results in the first three groups, and all that TrueRepo could not judge
- random samples of the other groups, and of the candidates that TrueRepo did not list

AI agents judged the pairs, not people: Claude Opus 5.6, in part Claude Opus 4.8. TrueRepo
itself uses fixed rules and no AI. Two agents read both repositories of a pair without knowing
what TrueRepo had said. A third one decided the 17 pairs where they differed or were not sure.
For the agents, a copy had commits, about ten identical or edited files, or several README
sentences in common with the project. That is close to TrueRepo's own idea of a copy.

TrueRepo's rules were fixed before the first answer was read, and they were not changed
afterwards.

## The result

| Group | Total | Judged | New | Right |
|---|---:|---:|---:|---:|
| Few source files, own download | 5 | 5 | 0 | 5 |
| Copy with a new download | 29 | 29 | 2 | 27 |
| Credited copy with a new download | 39 | 39 | 4 | 39 |
| Order unclear | 22 | 8 | 8 | 8 |
| Copy | 504 | 20 | 20 | 19 |
| Could not be judged | 10 | 10 | 0 | – |
| Few or no files in common | 223 | 15 | 15 | 11 |
| Not listed, same name | 661 | 15 | 15 | 15 |
| Not listed, another name | 3,091 | 10 | 10 | 9 |

- **New** pairs belong to projects that were not used to develop the rules, and had not been
  looked at before. TrueRepo was right about 68 of these 74.
- **Right** means that everything the group says is true. In the last three rows it means that
  the repository is not a copy.
- The results in the four copy groups belong to 72 of the 100 projects. The 27 right ones in
  "Copy with a new download" belong to 17.
- The agents looked for a credit in the README and the description only. 16 of these 27
  repositories name the project or its copyright holder in their licence files. TrueRepo shows
  that as well, but it does not change the group.
- In all 96 judged pairs of the four copy groups, the two repositories do share a substantial
  part. In "Order unclear", 7 of the 8 repositories had it before the project did. The three
  errors in these groups are about a download link or a credit.
- Of the 10 results that TrueRepo could not judge, 8 were unrelated to the project and 2 were
  gone.
- TrueRepo missed 5 copies among the 40 pairs in the last three rows. Four had edited, bundled
  or ported the code, and one had copied only a small part. Scaled up, that is a few hundred
  missed copies next to about 590 found ones, but 40 pairs allow only a rough guess.
- The 90% are weighted by the size of each group and leave out the results that TrueRepo could
  not judge. They rest mostly on the 35 pairs in the two largest groups.

## The search by commits

In the test, TrueRepo found candidates by name and by sentences of the description and README.
A copy with another name and its own README was missed. Since 27 December 2026 TrueRepo also
asks GitHub which repositories hold two commits of the project: the newest one it had when it
came to GitHub, and its oldest one. Such a repository is compared whatever it is called.

On 27 December the scan of the same 100 projects was repeated with this search:

- GitHub named 654 repositories for 70 of the projects. 293 of them had not been candidates
  before.
- TrueRepo listed 1,150 repositories instead of 832. All 318 new ones share commits with the
  project, and 270 of them have a name that does not contain the project's name, even when case
  and punctuation are ignored.
- 269 of the 318 share at least 20 commits and at least 20 identical files. 3 share a single
  commit and at most one file.
- The new results belong to 46 projects, and 82 of them to a single one. 76 projects now have
  at least one copy, before it was 72. This count leaves out "Order unclear", where the checked
  project may itself be the copy. With that group it would be 77, and 72 before.
- All 832 earlier results are still listed, each in the same group.

| Group | Before | Now |
|---|---:|---:|
| Few source files, own download | 5 | 5 |
| Copy with a new download | 29 | 45 |
| Credited copy with a new download | 39 | 125 |
| Order unclear | 22 | 56 |
| Copy | 504 | 686 |
| Could not be judged | 10 | 10 |
| Few or no files in common | 223 | 223 |

52 of the 318 new results were judged: all 16 in "Copy with a new download", and random samples
of the other three groups. Two agents (Claude Fable 5.2) read each pair without knowing
TrueRepo's group. They answered three questions: do the two share a substantial part, does the
README offer a download of its own, and does the repository name the project as its source, in
the README or the description? Their answers were the same for all 52 pairs.

| Group | New | Judged | Right |
|---|---:|---:|---:|
| Copy with a new download | 16 | 16 | 6 |
| Credited copy with a new download | 86 | 14 | 14 |
| Order unclear | 34 | 8 | 8 |
| Copy | 182 | 14 | 13 |

- All 52 repositories share a substantial part with the project.
- In "Copy with a new download", 6 repositories do not name the project as a source, neither in
  the README nor in the description. The other 10 name the project or its author there, but in
  a way that TrueRepo does not count as credit: 8 in words only (2 of these only in the
  description), 1 with a link to the author's account and 1 with a link to an earlier name of
  the project. TrueRepo only counts a link or `owner/name`, in the description or in a README
  line that the copy added: 1 of the 8 also has links to the project, but in lines that come
  from the project's own README. The test counted such a result as an error, and so does this
  table. A copy that is found by its commits alone often has a README of its own that says in
  words where the code comes from, so this error is far more common here than in the test.
- The 6 right ones belong to two projects that already had a right result in this group. The
  number of such projects stays at 17.
- The wrong result in "Copy" shares a single commit and no file with the project. Its README
  links to a licence text of its own, which the agents counted as a download.
- In "Order unclear", nobody asked who had the shared part first.

A repository that holds only the oldest commit may be the source of the project, or another
project made from the same source. The search by commits only keeps it if it is older or has
more stars, and of these the 15 with the most stars. It is then usually listed in the group
"Order unclear".

If one result is older than the checked project and has more stars, TrueRepo marks every other
result whose shared commits are all in that repository as well: "every shared commit is also in
…". Such a result may come from that repository, and not from the checked project. Of several
such older results, only the one that shares the most commits with the project is used. A result
in "Order unclear" may be the original itself, so it is only marked if that repository has more
stars than it has. In the scan, 20 of the 34 new results in "Order unclear" carry this note.
They belong to two projects that were made from an older project with more stars.

## The search by code

A copy that was uploaded as new files has no commit in common with the project. So TrueRepo also
searches GitHub's code if `GITHUB_TOKEN` is set ([how to set
it](../README.md#search-the-code-as-well)). It looks for two phrases of five to eight words from
the project's own source files, often a comment, a message or the name of a test. They come from
files that the project has had since its first days, because a later copy should have these too.
TrueRepo leaves out the lines of a licence, phrases with the project's name, phrases that
several of the files share, and phrases that GitHub finds in more than 300 files.

On 27 December the scan was continued with this search:

- 93 of the 100 projects have source files with such phrases, 4 of them with only one. For 70 of
  the projects GitHub named 736 repositories. 558 of these had not been candidates before.
- TrueRepo listed 1,549 results instead of 1,150. A repository that resembles two projects
  counts twice. 391 of the 399 new results share no commit with the project, and 373 have at
  least 20 identical files.
- 383 of the 558 are among the new results. The other 16 new results had been candidates before,
  but had not been compared. The remaining 175 of the 558 have too little in common with the
  project and are not listed, not even in `report.json`. Such a repository may only quote a
  line, or contain a library that the project contains as well, but it can also be a heavily
  edited copy.
- The new results belong to 45 projects, and 130 of them to a single one. 84 projects now have
  at least one copy instead of 76, again without "Order unclear".
- All 1,150 earlier results are still listed, each in the same group.
- The search misses most copies. 683 of the 1,150 earlier results hold at least one of the files
  that the phrases came from, unchanged. GitHub returned 139 of these 683, about one in five.

| Group | Before | Now |
|---|---:|---:|
| Few source files, own download | 5 | 5 |
| Copy with a new download | 45 | 109 |
| Credited copy with a new download | 125 | 158 |
| Order unclear | 56 | 214 |
| Copy | 686 | 829 |
| Could not be judged | 10 | 11 |
| Few or no files in common | 223 | 223 |

Some projects were made from an older one. For such a project the search by code also finds what
else was made from that older one. TrueRepo marks these results: "every identical file is also
in …, which had most of them first". The repository it names is another result, in the group
"Order unclear". It is older than the checked project, holds all of the identical files now or
in its history, and by commit dates it had more than half of them before the project did. Of
several such repositories, it is the one with the most stars. As above, a result in "Order
unclear" is only marked if the repository named has more stars than it has. The note is only
given if no commit is shared, and only in the four groups from "Copy with a new download" to
"Copy". If only the history of a result holds the project's files, it gets no note either,
because the few files that are still the same today say little. In the scan, 175 of the 399 new
results carry it, and 165 of them belong to two projects. Without such results, 82 projects have
a copy instead of 84.

69 of the 399 new results were judged: all 27 in "Copy with a new download" that carry no note,
random samples of the other three groups, and 8 results with the note. Two agents (Claude Opus
5.6) read each pair without knowing TrueRepo's group or its note, and a third one decided the
one pair where they differed. They answered the three questions [above](#the-search-by-commits)
and two more: is the shared part the project's own work, or does it come from a library or an
older project? And who had it first?

After that, the rules of both notes were changed, because the trial
[below](#if-you-name-the-copy) showed that the original itself could be marked: until then, a
result was marked whatever its own stars were. In the scan, ten new results lost the note about
identical files, and none lost the one about shared commits. One of the ten had been judged, and
the table counts it in "Order unclear".

| Group, results without the note | New | Judged | Right | Project's own work |
|---|---:|---:|---:|---:|
| Copy with a new download | 27 | 27 | 20 | 27 |
| Credited copy with a new download | 27 | 10 | 10 | 10 |
| Order unclear | 69 | 9 | 9 | 7 |
| Copy | 100 | 16 | 16 | 16 |

- The other 176 of the 399 new results are the 175 with the note and one that could not be read.
- All 69 repositories share a substantial part with the project. Sometimes that is only a part
  of the project, or a small part of the other repository.
- In all 53 pairs of the table that are not in "Order unclear", the shared part is the project's
  own work, and the project had it first.
- In "Order unclear", all 9 repositories are older than the project, but 7 of them took its work
  later. In the other two pairs, both took the shared part from a third project.
- The 7 errors in "Copy with a new download" are of the same kind as in the search by commits:
  these repositories name the project, its owner or its author, but only in words.
- The 20 right ones belong to five projects, 17 of them to only two. The other three projects
  have one each and had no right result in this group before, so the number of such projects
  rises from 17 to 20.
- 12 of these 20 repositories do name the project or its copyright holder in their licence
  files.
- For all 7 results that still carry the note, the agents also found that the shared part comes
  from elsewhere: from an older project, and in some of them for the most part from libraries.
  This is weak evidence: the agents were shown which older repositories hold the same files, the
  rule for the note was chosen with data of the same projects, and 5 of the 7 pairs belong to
  one project.
- The 69 pairs belong to 21 projects, and 29 of them to only two.

Even without the results that carry the note, six projects that had no copy before have one now.
One such copy of each was judged, for three of them in addition to the 69 pairs. In all six the
shared part is the project's own work.

## If you name the copy

The test started from the popular project each time. If you name a copy instead, TrueRepo first
has to find the project that it comes from. This was tried on 27 December 2026 with copies from
the scan:

- For 20 random projects, `truerepo check` got the name of one random copy of each. For 15 of
  them the original came first in the output. For the other 5 it was not found: these copies
  had a longer name than the original or a README of their own, so the searches by name and by
  sentence did not return it.
- After that, TrueRepo was changed to follow links. If the README of a project with fewer than
  1,000 stars links to an older repository with more stars, that repository becomes a candidate.
  Only the three repositories of other accounts that the README links to most are looked up.
  With this change the original came first for all 5, and for 20 of 20 copies of 20 other
  projects.
- With the search by commits as well, one random copy of each of 20 further projects was
  named. The original came first for all 20. Half of these checks took less than a minute and
  a half. The longest one compared 343 repositories and took seven minutes: its original has
  more than 200 copies, and they share commits with the copy that was named.
- The other copies of the original are listed as well, because they share commits with the named
  copy. Three such checks were simulated with the git data of the scan. 328 of the 332 results
  carried the note about shared commits that is described [above](#the-search-by-commits), all
  of them naming the original, and none of the 328 holds a commit that only the named copy has.
- The original is harder to find for copies that only the search by code had found. 42 projects
  have such copies. For 20 of them, one of these copies was picked at random and named, with a
  `GITHUB_TOKEN` set. The original came first for 11 of them and second for 3. For the other 6
  it was not in the output.
- This led to two changes. One original had come second only because it carried the note about
  identical files, so the rules of the notes were changed as described
  [above](#the-search-by-code). Two of the missing ones are linked in the README of the copy,
  but TrueRepo had not compared them, because neither the name nor the README is alike. Now it
  compares every project that becomes a candidate because of such a link. When these three
  copies were tried again, the original came first for two of them. The third copy also holds
  the code of a more popular project. There the original came fourth, behind that project and
  two others with the same code. So it is only in the list, and not among the three projects
  that the line "Older and with more stars" names above it.
- After these changes, 20 of the other 22 projects were tried in the same way. The original came
  first for 13 of them and second for 1, and for 6 it was not in the output. Half of these
  checks took less than 45 seconds, and the longest took a little over two minutes.
- For 18 of these 40 projects, the original would not have been a candidate without the search
  by code. This search found 8 of these 18.
- In the scan, 3 of these 40 copies carry the note about identical files. For all 3, the older
  project that the note names came first. The copy has more in common with it than with the
  project that the scan started from, called the original here, so the older one may be the real
  source. The numbers above count these 3 like all others: the original came second for 2 of
  them, and for 1 it was not in the output.

No agent judged these runs. They count how often the project from the scan was named first. The
scan had found all of these copies when it started from the original, so copies that it misses
are not among them.

## What the test does not show

- The agents can be wrong, even when two of them agree, because they are models of one family.
  The range of 77% to 95% does not cover that.
- Only 6 of the 73 results in the first three groups are new. The others had been looked at
  before, or belong to the 43 projects that were used to develop the rules. They say little
  about the next scan.
- The random samples come from the 57 less popular projects only, because the other 43 had been
  used to develop the rules.
- The 151 pairs belong to 47 projects. One project supplies 24 of them, and all 8 in "Order
  unclear" belong to another one.
- Lookalikes that the search did not return are missing here. For 19 of the 100 projects,
  GitHub had more results than TrueRepo reads.
- All projects were new and very popular. Other projects may give other numbers.
- The scan ran on Windows.
- Since the test, TrueRepo reads at least the newest version of a repository whose history is too
  large. In the test this concerned one repository, one of the 10 that could not be judged.
- Since the test, it also recognises older READMEs that were copied unchanged. For a project
  with fewer than 1,000 stars, it also looks for older projects with more stars: those of the
  same name, and those among the three repositories of other accounts that its README links to
  most. A linked project is also compared the other way round: are the files of the checked
  project in its history? Every project of the test had more than 1,000 stars. Repeated with the
  data of the test and without the searches by commits and by code, all 832 results stay in the
  same groups.
- The searches by commits and by code add candidates. The files of a repository that they find
  are always compared, whatever its name and README are. If it is older or has more stars, it is
  also compared the other way round; in the scan this changed no group. The results of these
  searches were not part of the test. Run again with the data of 27 December, but without a
  token, the published version lists the same 1,150 results as the scan with the [search by
  commits](#the-search-by-commits), each in the same group.

The judged pairs are not published, because they name other people's repositories.

## Known gaps

- A copy with a new name and a long, rewritten README is only found if it still holds one of the
  two commits that TrueRepo asks GitHub for or, with a `GITHUB_TOKEN`, one of the two phrases
  that it searches the code for. If such a copy was uploaded as new files, or if its history was
  rewritten, it holds neither commit, and without a token it is missed.
- GitHub's code search only looks at the main branch and at files under 384 KB, and it does not
  know every repository.
- The search by code needs phrases that few other files have. 7 of the 100 projects have no
  source files, so there is nothing to search for. Comments in Chinese, Japanese or Korean hardly
  ever give a phrase, because TrueRepo needs several longer words with spaces between them.
- GitHub's commit search only looks at the main branch of a repository. Projects whose history
  is too large to read or takes too long to download are not searched by commits at all.
- GitHub's commit search does not know every repository. In the scan by commits it did not
  return 8 of the 661 listed repositories that hold the commit it was asked for, and for 3 of
  the 100 projects not even the project itself. The other searches found these 8, and the search
  by code later found one more. How many it missed that no search found is unknown.
- A repository that holds the oldest commit, but not the newest one the project had when it came
  to GitHub, is left out unless it is older or has more stars, because it may come from the
  project's source. A copy of an earlier state of the project is left out in the same way. The
  only exception is a repository that another search finds as well. If the search by code finds
  it, it is always compared. If one of the other searches finds it, it is compared if it has the
  same name, a README like the project's or too short to compare, or a similar name together
  with a similar topic. A name that contains the project's name is not enough on its own. In the
  scan by commits this rule left out 3 repositories, and one of them has such a name.
- A repository that shares a single commit with the project is listed as sharing content, even
  if no file is the same.
- If you name a copy, its original can be found if it has the same name, shares a sentence of
  the description or README, holds one of the two commits or, with a `GITHUB_TOKEN`, one of the
  two phrases searched for in the code, or is among the three repositories of other accounts
  that the copy's README links to most (the conditions are [above](#if-you-name-the-copy)). Even
  then it can be missed, because GitHub's search does not return everything.
- The files of a project that the README links to in this way are always compared. Sometimes
  nothing but the link speaks for it, or the link and a shared sentence. Then two rules apply:
  It is not listed if the two have few or no files in common. And if its history takes more than
  about 10 MB, only the files of its newest version are read, unless its README is too short to
  compare. So if the checked project is a copy of an older version of it, the output may not
  list it. If only a shared sentence leads to a project with another name, its files are only
  compared if the two READMEs are alike, if its README is too short to compare, or if name and
  topic are both similar. Otherwise the output does not mention the project.
- A credit that uses an earlier name of the project is not recognised as a link to it.
- The note that an older project has every shared commit is only given if that project also has
  more stars than the checked one, because an old repository can be filled with a newer project.
  So if the checked project was made from an older project with fewer stars, other repositories
  made from that older project are listed like copies of the checked one, without the note. For
  5 of the 100 projects in the scan, an older repository also held the commit that TrueRepo
  asked for.
- The note about shared commits names a single repository. Of several older results with more
  stars it is the one that shares the most commits with the project, and of equals the one with
  the most stars. A result whose shared commits are not all in that one gets no note, even if
  they are all in another one of them. Stars can also point to the wrong one: a repository that
  was filled later may have more stars than the real source. If both share as many commits with
  the project, the note names the filled repository, and the real source carries it too. The
  note is left out as well if the history of the project or of the result could only be read in
  part.
- The note about identical files goes by commit dates, and these can be set freely. If a
  project's history was rewritten, its files look newer than they are. Then an early copy can be
  named as the repository that had them first, if its repository was created before the
  project's. A result gets no note if even one of its identical files is missing in the older
  repository, or if the history of the project or of the older repository could only be read in
  part. Then it is listed like a copy of the checked project.
- This note only says who had the files before the checked project did, not where they were
  first. Of several older repositories that fit, it names the one with the most stars. So if you
  name a copy, and another copy that is older than it has more stars than the original, the
  original can carry the note. The same is true of the note about shared commits.
- A real copy of the checked project can carry the note about identical files too. For example,
  if it left none of the project's own files unchanged, the only identical files are those that
  the project took from the older repository. That repository may also have taken the project's
  own files later.
- The line "Older and with more stars" names at most three projects. If the checked project
  contains several popular libraries, its original may only appear in the list below that line.
- The comparison the other way round is made for a project that the README links to, and for one
  that was found by its commits or code and is older or has more stars. An older project that
  was only found by its name is not compared this way. If just its history holds the files of
  the checked project, it is listed under "Few or no files in common" or, if neither its README
  nor its topic is similar, not at all. In the scan this concerns one listed result.
- A copy that kept only a few files unchanged is often not recognised as one.
- A README that mentions the original without a link or `owner/name` does not count as credit.
- A copy may start from an older README and edit it. TrueRepo usually reads up to three older
  versions that fit the dates of the copy. Lines from any other version can look new.
- A relative link in a copied README leads to the copy's own files, but it does not count as
  a new download, because it was there before.
- Links to Google Drive, Dropbox, short links and files on websites whose address does not name
  the project are shown, but they do not count as the repository's own download. A link to a
  download page on a website, instead of a file, is not shown.
