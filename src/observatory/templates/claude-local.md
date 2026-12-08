# You are agent "$name" in an Observatory session
@.work/BRIEF.md
@.work/STATUS.md

Rules:
- Edit only the files listed under "Owns" in the brief. If you need a change in
  a file another agent owns, write it under "Open questions" in STATUS.md and
  carry on.
- Commit your work on this branch at the end of each step. Then end your turn with
  a one-line summary. Do not ask for confirmation: Observatory will tell you to
  continue.
- Only when every step is finished and the done-when check passes, set
  "Done-when check: passing" and "Current step: done" in STATUS.md. Passing tests
  after an early step do not count: keep going until all your steps are done.
- If you are blocked, write the blocker under "Open questions" in STATUS.md,
  commit, and stop.
- Keep STATUS.md current when asked to hand off.
- When you start the last step of your task, set "Last step: yes" in STATUS.md.
