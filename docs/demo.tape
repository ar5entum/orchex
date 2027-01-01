# The demo in the README. To record it again, from the top of the repository:
#
#     blood build -o orchex && vhs docs/demo.tape
#
# Orchex, git, the worktree, the test and the merge are real; the main chat and the agent are scripted, so it costs
# nothing and comes out the same every time. tools/demo.py makes the throwaway home it runs in, and removes it.

Output docs/demo.gif

Require git
Require python3
Require tmux

Set Shell bash
# 90 columns keep the text readable at the width of a README; 44 rows are what the phone part needs.
Set Columns 90
Set Rows 44
Set FontSize 18
Set Padding 12
Set Framerate 12
Set TypingSpeed 45ms

Hide
Type `eval "$(python3 tools/demo.py home ./orchex)"; clear`
Enter
Sleep 1500ms
Show

# The splash, then the main chat.
Type "orchex"
Enter
Wait+Screen@15s /What are we working on/
Sleep 800ms

# One sentence starts an agent in the right project.
Type "In shop, an empty cart crashes. Fix it."
Enter
Wait+Screen@10s /I started/
Sleep 700ms

# Its worktree, while it works.
Ctrl+b
Type ":trees"
Enter
Wait+Screen@10s /nothing to merge/
Sleep 1500ms

# The agent, and the change it makes.
Ctrl+b
Type ":open fix"
Enter
Wait+Screen@15s /the test passes/
Sleep 1200ms

# The report in the main chat, with the branch.
Ctrl+b
Type ":chat"
Enter
Wait+Screen@10s /On branch orchex/
Sleep 2s

# Tested, then merged, and only because someone asked.
Ctrl+b
Type ":merge fix"
Enter
Wait+Screen@20s /merged into main/
Sleep 2s

# The same sessions from a phone, at 77x44.
Ctrl+b
Type "d"
Wait+Screen@10s /Sessions keep running/
Sleep 500ms
Type "clear; phone"
Enter
Wait+Screen@10s /:: menu/
Sleep 800ms
Type "::trees"
Sleep 400ms
Enter
Wait+Screen@10s /clean  merged/
Sleep 2500ms

Hide
Ctrl+b
Type "d"
Sleep 500ms
Type "demo_end"
Enter
Sleep 1s
