#!/bin/sh
# scene.sh — clean scene card for the demo tape (demo/demo.tape).
# Usage: scene.sh "TITLE" [note1] [note2] [note3]
# Clears the screen and prints a styled card — the tape never types raw
# escape sequences (the first video draft did, via inline printf, and it
# looked like garbage on screen; this keeps every escape inside this file).

title="$1"
shift

clear
printf '\n'
printf '  \033[1;36m==  %s\033[0m\n' "$title"
printf '  \033[36m==========================================================================\033[0m\n'

if [ $# -gt 0 ]; then
    printf '\n'
    for note in "$@"; do
        printf '     %s\n' "$note"
    done
fi

printf '\n'