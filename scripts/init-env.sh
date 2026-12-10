#!/bin/sh
set -euC

cd "$(dirname "$0")/.."
templates=$(git ls-files -- ':(glob)**/.env.example')
commit=$(git rev-parse HEAD)
release_tags=$(git tag --points-at "$commit" --list 'v*.*.*')
printf '%s\n' "$templates" | while IFS= read -r template; do
    [ -n "$template" ] || continue
    target=${template%.example}
    [ ! -e "$target" ] && [ ! -L "$target" ] || continue
    if [ "$target" = .env ] && [ -n "$release_tags" ]; then
        sed "s/^GHCR_IMAGE_TAG=[^[:cntrl:]]*/GHCR_IMAGE_TAG=sha-$commit/" "$template" > "$target"
    else
        cat "$template" > "$target"
    fi
    printf 'Creado %s\n' "$target"
done
