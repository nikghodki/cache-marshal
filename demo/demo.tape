# Cache Marshal — product demo tape (render from the repo root).
#
# The whole show is ONE orchestrated command: demo/player.sh clears the
# screen, prints styled scene cards, echoes each real command as a clean
# "$ ..." line, and streams genuine output (scene 4 runs the cage turn
# live, ~45 s). demo/build_video.py then trims the typed-command opening
# (frame 0 becomes the first slide) and interleaves the presentation
# slides at the scene stamps — so ZERO command lines are visible in the
# final video.
#
# Render (this VHS build does NOT wait for commands — the tape ends on a
# long Sleep; player.sh writes wall-clock start/scene/end stamps to
# /tmp/marshal-demo-*.ts for the trim and slide boundaries):
#   rm -f /tmp/marshal-demo-*.ts /tmp/marshal-demo-scenes.txt
#   MARSHAL_DEMO_HOST=user@host vhs demo/demo.tape
#   python3 demo/build_video.py

Output "demo/demo.mp4"
Set FontSize 20
Set Width 1280
Set Height 720
Set Margin 6

Type "bash demo/player.sh"
Enter
Sleep 185s
