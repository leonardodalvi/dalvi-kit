# Note templates (defaults)

Use these only when the project has no templates of its own. Frontmatter keys
and the `type` values come from the project's rules; the ones below are the
defaults. Write the section headings in the notes language.

## Hub note: one per book

File: `<books folder>/<book-slug>.md`

```markdown
---
type: book
status: active
created: YYYY-MM-DD
tags: [book, <theme>]
title: "<title>"
authors: ["<author>", "<author>"]
year: <year>
edition: "<edition or null>"
isbn: "<isbn-13>"
language: <book language>
file_sha256: <sha256 from the manifest>
---

# <Title> (<first author>, <year>)

## Thesis
Two to five lines: what the book argues, in your words.

## Map of notes
### Ch. 1: <chapter title>
- [[<concept-slug>]]: one line on what it holds
### Ch. 2: <chapter title>
- …

## Gaps
- <concept the book names but doesn't explain> (ch. N): why it wasn't extracted

## Discarded
- <category>: what was left out and why (anecdotes in ch. 3, exercises, …)

## Ingestion
- Date: YYYY-MM-DD · extractor: <extractor> · sections left out: <list>
- Original file: kept outside the knowledge base (identified by `file_sha256`)
```

## Concept note: one idea, possibly from several books

File: `<concepts folder>/<concept-slug>.md`

```markdown
---
type: concept
status: active
created: YYYY-MM-DD
tags: [<concept|framework|procedure|heuristic|data>, <theme>]
source: ["[[<book-hub>]]"]
---

# <Concept name, in the book's terms>

## Definition
One paragraph.

## How to apply
For a procedure: the complete numbered steps, with conditions and failure
modes. For a framework: its parts and how they relate.

## When not to
Limits and counter-indications the sources give.

## Related
- [[<existing or new note>]]: why it relates

## Sources
- [[<book-hub>]], ch. <n>, p. <pages>

## Divergences
Only when sources disagree: what each one says, attributed.
```

When a second book enriches the note, add it to `source` and to Sources, add
what it brings attributed to it, and never rewrite what the first source said.
