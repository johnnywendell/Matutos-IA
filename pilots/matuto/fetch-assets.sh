#!/bin/sh
set -eu
pilot=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
assets=${1:-"$pilot/work/phonetic/assets"}
mkdir -p "$assets"
while read -r expected filename url; do
    file="$assets/$filename"
    if [ ! -f "$file" ]; then
        temporary=$(mktemp "$assets/.download-XXXXXX")
        trap 'rm -f -- "$temporary"' EXIT HUP INT TERM
        curl -fLSs --retry 2 --max-time 180 "$url" -o "$temporary"
        printf '%s  %s\n' "$expected" "$temporary" | sha256sum -c -
        mv -- "$temporary" "$file"
        trap - EXIT HUP INT TERM
    fi
    printf '%s  %s\n' "$expected" "$file" | sha256sum -c -
done < "$pilot/assets.tsv"
