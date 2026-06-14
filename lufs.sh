#!/usr/bin/env bash

if [ $# -ne 1 ]; then
    echo "LUFS Analyzer"
    echo
    echo "Measures duration, integrated loudness (LUFS) and peak level"
    echo "for all WAV files in the specified directory."
    echo
    echo "Usage:"
    echo "  ./lufs.sh <directory>"
    echo
    echo "Example:"
    echo "  ./lufs.sh example/assets/audio"
    echo
    exit 1
fi

DIR="$1"

if [ ! -d "$DIR" ]; then
    echo "ERROR: Directory not found:"
    echo "  $DIR"
    exit 1
fi

printf "%-40s %-10s %-10s %-10s\n" "FILE" "DURATION" "LUFS" "PEAK"
printf "%-40s %-10s %-10s %-10s\n" \
       "----------------------------------------" \
       "----------" \
       "----------" \
       "----------"

for f in "$DIR"/*.wav; do

    [ -f "$f" ] || continue

    DURATION=$(ffprobe -v error \
        -show_entries format=duration \
        -of default=noprint_wrappers=1:nokey=1 \
        "$f" | \
        awk '{printf "%.1f", $1}')

    LUFS=$(ffmpeg -i "$f" \
        -af loudnorm=print_format=summary \
        -f null - 2>&1 | \
        grep "Input Integrated" | \
        awk '{print $3}')

    PEAK=$(ffmpeg -i "$f" \
        -af volumedetect \
        -f null - 2>&1 | \
        awk -F'max_volume: ' '/max_volume/ {print $2}' | \
        sed 's/ dB//')

    printf "%-40s %-10s %-10s %-10s\n" \
           "$(basename "$f")" \
           "$DURATION" \
           "$LUFS" \
           "$PEAK"

done