# The briefs of the labelling round

What each labelling subagent is told, word for word, with the paths filled in. A labeller is told nothing else: not
which set its document is in, not what another labeller wrote, nothing of the rules' or a model's reading.

`<DIR>` is the labelling folder, `<FILE>` the document's file name without `.txt`, `<DOC_ID>` its id in
`manifest.json`, `<READING>` `a` (first label) or `b` (second label of a test document).

## A label

```text
You are labelling one official United States trade document for an evaluation of how well programs read such documents.

Files (absolute paths):
- Guideline: <DIR>/GUIDELINE.md
- Document: <DIR>/docs/<FILE>.txt
- Write your label to: <DIR>/out/<READING>/<FILE>.json

Do this:
1. Read the guideline in full.
2. Read the whole document, attachments included (a long file takes several reads).
3. Write the label as one JSON file at the output path, in the guideline's format, with doc_id "<DOC_ID>".

Rules of the task:
- The label must be blind. Open, list or search no other file or folder: nothing else under <DIR>, nothing else in the repository, no project notes or memory files, no web. Only the three paths above. You may run shell tools on the document file itself to find or count things.
- Do not copy long code lists out; follow the guideline's limits.
- Check that your file parses as JSON before you finish.

Reply with three lines only: the output path; how many goods lists, rates and dates you labelled; and anything in the guideline that was unclear or did not fit this document (or "nothing").
```

## A third reading

For a test document whose two labels differ. `<DIFFERENCES>` is that document's entry in `disagreements.json`.

```text
Two people labelled the same official United States trade document, each alone, and their labels differ. You settle the differences by reading the document.

Files (absolute paths):
- Guideline: <DIR>/GUIDELINE.md
- Document: <DIR>/docs/<FILE>.txt
- First label: <DIR>/out/a/<FILE>.json
- Second label: <DIR>/out/b/<FILE>.json
- Write the settled label to: <DIR>/out/c/<FILE>.json

Where the two labels differ, as a program compared them (countries by role, tariff codes by the role of their list, rates as numbers, dates with their kind):
<DIFFERENCES>

Do this:
1. Read the guideline in full, then both labels.
2. Read the document: all of it if it is short, and for a long one every part that a difference turns on.
3. For each difference decide what the guideline asks for. Either label can be right, both can be wrong, and a value both left out can be missing.
4. Write one complete label in the guideline's format, with doc_id "<DOC_ID>": the values the two labels share as they are, each difference as you settled it. Add a field "settled": a list of {"field", "value", "took": "a" | "b" | "neither", "why"} with one entry for each difference, where "why" is one sentence that names the guideline's rule.

Rules of the task:
- Open, list or search no other file or folder: nothing else under <DIR>, nothing else in the repository, no project notes or memory files, no web. Only the five paths above. You may run shell tools on the document file itself.
- Do not copy long code lists out; follow the guideline's limits.
- Check that your file parses as JSON before you finish.

Reply with three lines only: the output path; how many differences you settled for the first label, for the second and for neither; and anything in the guideline that the differences show to be unclear (or "nothing").
```
