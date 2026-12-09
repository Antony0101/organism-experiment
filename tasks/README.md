# Task list

This folder tracks new work requested by the user. Each task has a stable ID,
its own Markdown file, and an entry in the list below. The existing engine and
editor roadmaps remain in [plans/](../plans/README.md).

## Tasks

No tasks have been recorded yet. The first task will be **TASK-001**.

| Done | ID | Task | Status |
| --- | --- | --- | --- |

Keep completed tasks in this table and keep their files so the work and its
verification can be reviewed later. Only check the Done box when the task is
complete.

## How to use this list

- **“Add a task: …”** records the request without implementing it.
- **“Implement TASK-001”** implements that task, checks the result, and updates
  its file and this table.
- **“Implement the next task”** selects the earliest Todo task by ID whose
  dependencies are complete.
- **“Implement the next 3 tasks”** handles them one at a time, checking each
  before moving to the next.
- **“Show pending tasks”** lists Todo, In progress, and Blocked tasks.

A task can also be selected by its title when the match is clear. An explicit
user priority takes precedence over ID order. If a task is blocked, record what
is needed and report it; do not silently substitute a different task.

## Adding a task

1. Read this index and existing task files. Choose the next unused ID; never
   reuse or renumber an ID, including a completed task's ID. Use at least three
   digits, starting with `TASK-001`.
2. Copy [TEMPLATE.md](TEMPLATE.md) to `NNN-short-title.md`, for example
   `001-improve-world-input-help.md`.
3. Record the user's request, the intended scope, and observable acceptance
   criteria. Keep implementation work small enough to review. List any known
   dependencies, and flag unresolved requirements without inventing decisions
   that materially change the request.
4. Set the status to **Todo** and add a linked row to this index, using the
   format below. Remove the initial empty-list notice when adding the first
   task.

```markdown
| [ ] | TASK-001 | [Improve world input help](001-improve-world-input-help.md) | Todo |
```

Adding a task does not authorize implementing it. If the user asks to add and
implement it together, do both in that order.

## Implementing a task

1. Read its request, scope, acceptance criteria, dependencies, and any existing
   notes. Inspect repository guidance and current changes before editing.
2. Set its status to **In progress** in both the task file and this index.
3. Implement the requested work, preserving unrelated changes. Update the
   checklist as work finishes.
4. Run appropriate checks against the acceptance criteria. Record the actual
   commands or manual checks and their results, including relevant limitations.
   Documentation changes can use direct content and link checks.
5. When all acceptance criteria are met and required checks pass, set the status
   to **Done** in both places and change the index checkbox to `[x]`. Record what
   changed in the completion notes and report the result.

Do not mark incomplete work Done. If progress requires missing information or a
dependency, use **Blocked**, leave the index checkbox unchecked, and record the
reason and what would unblock it. When work resumes, return it to **In progress**.
If a user changes a completed task's scope, record the follow-up as a new task
unless they explicitly ask to reopen the original.

## Status meanings

| Status | Meaning |
| --- | --- |
| Todo | Recorded and waiting for an implementation request. |
| In progress | Implementation has started; work or verification remains. |
| Blocked | A specific missing input or dependency prevents progress. |
| Done | Acceptance criteria are met, checks are recorded, and no required work remains. |

The task file holds the detailed record; keep the index synchronized with it.
`TEMPLATE.md` is a starting point, not a pending task. Do not import historical
plan steps or earlier conversation requests unless the user asks.
