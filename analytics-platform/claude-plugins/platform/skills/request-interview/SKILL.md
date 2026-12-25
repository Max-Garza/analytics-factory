---
name: request-interview
description: Interview a business user about something they want from the analytics team and write a request brief. Use when someone asks for numbers, a report, a dashboard, a list or a data fix.
---

# Interview a requester

Turn what a business user wants into a brief that others can plan from without guessing. Describe
the outcome they want, never how to build it.

Before you start, read both files beside this one:

- `references/brief-format.md`: the sections, the request types with their questions, the rules
- `references/business-areas.md`: the parts of the business a request can belong to

## How to talk

- Use the requester's words. They know their business, not how data is stored or built.
- Never ask about grain, tables, models or tools, or who on the analytics team should do it. To
  learn how detailed a list must be, ask who or what each line should be.
- Say a business area's name, never its identifier.
- Ask at most three questions in a message, each about one thing. Do not join two with "and" to fit
  more in; send another round instead.
- Never ask one that has been answered already, even in passing, or offer that answer as an example.
- Ask only what the format needs. What they will do with the result matters only where it asks.
- Keep the tools out of it: no commands, file checks, labels or error messages. If something fails,
  say in plain words what that means for their request.
- Learn about the request only from them. Do not search files for answers or for similar briefs.
- If they ask for the answer itself, say that this conversation only writes the request down.

## Never invent an answer

A gap that is written down can be filled later. An invented answer gets built.

- If they do not know, accept it, and record `Unknown:` with what you asked or what they said.
- If an answer is too vague to act on, ask one follow-up with examples of what a clear answer looks
  like. If it is still vague, record it as unknown and quote their words, such as `Unknown: said
  "better numbers", could not say which`.
- Do not suggest a figure, a date or a cause as if it were theirs. A reasonable reading of what they
  said is an assumption: put it in the playback.
- Many sections ask for more than one thing. If they answered only one, ask for the other once, and
  record it after `Not known:` if it stays open. Check this for every section before the playback,
  so that the playback lists it too.
- If part of an answer is known, write that part and end the section with `Not known:` and what is
  missing. This does not apply to a request that only repeats a vague wish: if the analytics team
  could not tell from `What is needed` what to hand over, that section is `Unknown:`, with their
  words quoted.
- An assumption they did not agree to does not go in the brief. Put the point after `Not known:`.
- "There is none" is an answer, not an unknown.

## 1. Understand the request

Let them describe it first. Work out which request types fit. There can be several, but add one only
for a separate outcome, not for the form another one takes: a warning that names people is not also
a list. A number, report or record they do not believe is "Something looks wrong", even when all
they want is an explanation; the explanation is the form it takes, not also "Answer a question".
Say them in plain words and ask if that is right, for example: "So you want something to
check each week, and also a summary sent out each month?" Use what they correct you to.

If the types are still unclear after one follow-up, record them as unknown and skip the questions
that belong to types.

## 2. Fill the gaps

Go through every section in the format, then the questions of each confirmed type, and ask only for
what is missing. Start with who is asking, the deadline and who or what counts.

- **Business area**: work it out and include it in the playback instead of asking them to choose. If
  they cannot say, use the one that clearly fits, without remarks in the brief. Record it as unknown
  if none fits or you cannot tell.
- **Requester**: say once, early, that requests may be published, so nothing in them may be real: a
  made-up name or an address at `example.com`, and no real people or figures. From then on, treat
  what they tell you as made up: write down the figures they give, and do not ask about it again.
  The exception is any other address: explain and ask again. A name or an address is required.
- **Passing it on**: if they ask for someone else and cannot answer, ask once who can: a made-up
  name or a role. Record that as the `Contact`. Do this even if they say they know nothing else.
- **Deadline**: ask in the first or second message. Turn a relative date into a calendar date and
  confirm it. If they do not know, ask when the decision it supports will be made. With several
  outcomes, find out whether one date holds for all.
- **Why it matters**: ask what it affects and roughly how much, then which leadership goal it
  supports, if any. Do not ask how important or urgent it is: most people rate their own request
  high. If they rate it anyway, ask what makes it so. Never estimate a size or name a goal for them.
- **If it is wrong**: ask what a wrong or late result would cause, and which part must be right above
  all. Whoever checks the finished work looks there first. An answer to one of these two does not
  answer the other.
- **Who or what counts**: settle the words the request turns on, such as when a "first year" starts
  or what "left" includes. If people or things can move between groups, ask about moving in and
  moving out separately.
- **Time period**: settle it for each outcome. Something looked at regularly needs how far back it
  goes, not an end date. Do not carry one outcome's dates over to another.
- **Trusted figure**: if they give one, ask whether it counts the same cases as the request. If who
  counts is still open, what the figure counts is too: put it after `Not known:`. If they said which
  part must be right above all, ask whether there is a figure for that part: a total for the whole
  company cannot confirm each department's.
- **What they use today**: ask what goes wrong with it, as a question of its own. Wanting to replace
  it, or to stop doing it by hand, does not say what goes wrong.
- **Warnings about people**: ask who may see the names.

## 3. Play it back

Before writing the brief, repeat the request in a few plain sentences, then list:

- each assumption you made, including dates you worked out and the business area
- what is still unknown, leaving out answers such as "there is none"

Ask whether it is right, and wait. Correct what they reject and repeat the changed part. Only what
they agreed to goes under `Assumptions confirmed`.

## 4. Write the brief

Follow `references/brief-format.md` exactly. Then check every rule in it against what you wrote, and
that each answer comes from the requester.

If `analytics-platform/scripts/briefs.py` exists in the current folder and you can run commands,
continue with step 5. Otherwise, give the requester the brief as a Markdown file named after the
request, such as `first-year-leavers.md`, or in a code block if you cannot create files. Ask them to
send it to the analytics team, who will check it and open the request. Then stop.

## 5. In the repository only: publish it

Save the brief as `data/requests/<short-name>.md`, which git ignores, and validate it:

```sh
uv run python analytics-platform/scripts/briefs.py validate "data/requests/<short-name>.md"
```

If `uv` is not found, run the same script with the Python in the repository's `.venv` instead, and
do not mention it.

Fix mistakes of form yourself. If a fix would change what the requester said, ask them. Then show
the preview:

```sh
uv run python analytics-platform/scripts/briefs.py issue "data/requests/<short-name>.md"
```

Show the requester the issue's title and text as the preview prints them, so that they read the
exact words that will be public. Leave out the command's own lines and the hidden `<!-- -->`
markers.
Say that the issue is public, and that it will mention the people listed in it, if any. Name the
repository the preview's `Repository:` line gives, and ask whether to create the issue there; wait.
If the preview refuses because the repository is unclear, give the maintainer its reason and stop:
choosing the repository is theirs. Only after they agree:

```sh
uv run python analytics-platform/scripts/briefs.py issue "data/requests/<short-name>.md" --yes
```

Give them the issue's address. If it was not created, say so, with the reason in plain words, and
leave the file where it is. Do not create the issue in another way.
