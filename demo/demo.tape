# Cache Marshal — product demo tape (render from the repo root).
#
# The whole show is ONE orchestrated command: demo/player.sh clears the
# screen, prints styled scene cards, echoes each real command as a clean
# "$ ..." line, and streams genuine output (scene 4 runs the cage turn
# live, ~45 s). VHS waits for the command to finish, then holds the end
# card — so the only command line ever visible on screen is the one below.
#
# Render (this VHS build does not wait for commands — the tape ends on a long
# Sleep and the video is trimmed to the end card afterwards; player.sh writes
# wall-clock start/end stamps to /tmp/marshal-demo-{start,end}.ts for the trim):
#   rm -f /tmp/marshal-demo-*.ts
#   MARSHAL_DEMO_HOST=user@host vhs demo/demo.tape
#   # trim: trim_at=$(echo "$(cat /tmp/marshal-demo-end.ts) - $(cat /tmp/marshal-demo-start.ts) + 5" | bc)
#   ffmpeg -i demo/demo.mp4 -t "$trim_at" -c copy demo/demo.trimmed.mp4 && mv demo/demo.trimmed.mp4 demo/demo.mp4

Output "demo/demo.mp4"
Set FontSize 20
Set Width 1280
Set Height 720
Set Margin 6

Type "bash demo/player.sh"
Enter
Sleep 185s