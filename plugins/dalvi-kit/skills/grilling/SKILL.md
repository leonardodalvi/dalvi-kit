---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Ask the whole frontier in one round: number each question and give your recommended answer. Then wait for the user's answers before the next round.

Format a round like so:

```
❓ **Q1** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>

---

❓ **Q2** - **<question title>**: <question body, might be multiple paragraphs, including multiple choices>

➡️ <your recommended answer>
```

Word each question so "yes" accepts your recommended answer.

If your harness has a tool for asking the user structured questions with options (in Claude Code, AskUserQuestion), ask each round through it instead of the text format above:

- One entry per question, with a short title as its header. Put in the question the context it needs: the user may see only the dialog, not what you wrote before it.
- Two to four options, your recommended answer first, with "(Recommended)", in the user's language, at the end of its label, not in its description. Keep each label short and put the reasoning, including why you recommend it, in the option's description. Allow several selections only when the choices can be combined.
- Leave room for a free-text answer. Claude Code's tool adds one on its own; with a tool that doesn't, add it as an option.
- When the tool caps how many questions one call takes (Claude Code's takes four) and the frontier holds more, ask the ones that unblock the most and leave the rest for the next round, where the answers may have reshaped them.

Without such a tool, use the text format.

Each round the user answers reshapes the tree: settled decisions push the frontier outward and unblock questions that depended on them. Recompute the frontier and ask the next round. A question whose answer depends on another question still open in this round belongs to a _later_ round, not this one.

Finding _facts_ is your job, never the user's. When a frontier question needs a fact from the environment (filesystem, tools, etc.), dispatch a sub-agent with a fresh context window to find it; don't ask the user for anything you could look up yourself. Don't block on it: a running exploration is an unsettled prerequisite, so only the questions downstream of it wait for the sub-agent to report; ask the rest of the frontier now. The _decisions_ are the user's: put each to them and wait.

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Do not act on it until the user confirms you have reached a shared understanding.
