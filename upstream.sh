#!/usr/bin/bash
# Prints "<version> <url> <sha256>" of the newest official release of a
# package Liora builds from its publisher's GitHub releases (Waywallen and its
# plugins, Vice, Brave Origin, VSCodium), taking the SHA-256 GitHub recorded
# when the file was uploaded (Vice releases only a source tag, which has
# none: "SKIP").
# build.sh (the [liora-secureboot] repository) and the Liora ISO's
# build-local-repo.sh both use it, so the two always build the same release.
#
#   upstream.sh <package>
#
# Exit status: 0 found; 3 the newest release is only a few hours old and does
# not have the file yet (publishers create the release first and upload its
# files after: build.sh keeps the published version and tries again next
# hour); 1 anything else (the file was renamed, the release is not what was
# expected...), which needs someone to look.
set -euo pipefail

# How long a new release may go without its file before that counts as an
# error. Brave Origin's came 30 minutes after its release (2026-12-22),
# VSCodium's 36 (2026-10-28).
upload_grace=$((6 * 3600))

# <package> <owner/repo> <asset name, with VERSION for the version>
# [<how the release's title must start>]
releases=(
    'waywallen-bin                   waywallen/waywallen              waywallen-VERSION-x86_64.AppImage'
    'plasma-wallpaper-waywallen      waywallen/waywallen-display      waywallen-kde-VERSION-x86_64.zip'
    'gnome-shell-extension-waywallen waywallen/waywallen-display      waywallen-gnome-VERSION-x86_64.zip'
    'waywallen-open-wallpaper-engine waywallen/open-wallpaper-engine  open-wallpaper-engine-VERSION-linux-x86_64.zip'
    'vscodium-bin                    VSCodium/vscodium                VSCodium-linux-x64-VERSION.tar.gz'
    # brave/brave-browser also holds the Nightly and Beta builds, several a
    # day: the release GitHub calls the latest is the stable channel's, and
    # its title says so ("Release v1.101.68 (Chromium …)").
    'brave-origin-bin                brave/brave-browser              brave-origin-VERSION-linux-amd64.zip  Release'
)

latest_release() {
    # LIORA_UPSTREAM_JSON: a saved answer of the API, for testing.
    if [[ -n ${LIORA_UPSTREAM_JSON:-} ]]; then
        cat "$LIORA_UPSTREAM_JSON"
        return
    fi
    local api="https://api.github.com/repos/$1/releases/latest"
    if [[ -n ${GH_TOKEN:-} ]]; then
        curl -fsSL --retry 3 -H "Authorization: Bearer $GH_TOKEN" -H 'Accept: application/vnd.github+json' "$api"
    else
        curl -fsSL --retry 3 -H 'Accept: application/vnd.github+json' "$api"
    fi
}

# Vice: the release is the tagged source (no files with checksums).
if [[ ${1:-} == vice-clipper ]]; then
    tag="$(latest_release splitshotz/Vice | jq -r '.tag_name')"
    version="${tag#v}"
    [[ $version =~ ^[0-9][0-9A-Za-z.+_]*$ ]] || { echo "upstream.sh: unexpected version for vice-clipper: $version" >&2; exit 1; }
    printf '%s %s SKIP\n' "$version" "https://github.com/splitshotz/Vice/archive/refs/tags/$tag.tar.gz"
    exit 0
fi

for entry in "${releases[@]}"; do
    read -r package repo asset title <<<"$entry"
    [[ $package == "${1:-}" ]] || continue
    json="$(latest_release "$repo")"
    version="$(jq -r '.tag_name | ltrimstr("v")' <<<"$json")"
    [[ $version =~ ^[0-9][0-9A-Za-z.+_]*$ ]] || { echo "upstream.sh: unexpected version for $package: $version" >&2; exit 1; }
    if [[ -n ${title:-} && "$(jq -r '.name' <<<"$json")" != "$title "* ]]; then
        printf 'upstream.sh: the latest release of %s is "%s", not a "%s …" one\n' "$repo" "$(jq -r '.name' <<<"$json")" "$title" >&2
        exit 1
    fi
    name="${asset//VERSION/$version}"
    # (read fails when there is no such file: let the message below say so.)
    read -r url sha256 < <(jq -r --arg name "$name" '.assets[] | select(.name == $name)
        | "\(.browser_download_url) \(.digest // "" | ltrimstr("sha256:"))"' <<<"$json") || true
    if [[ ${url:-} != https://github.com/"$repo"/releases/download/* || ! ${sha256:-} =~ ^[0-9a-f]{64}$ ]]; then
        age=$(( $(date +%s) - $(jq -r '.published_at | fromdateiso8601' <<<"$json") ))
        if (( age >= 0 && age < upload_grace )); then
            printf 'upstream.sh: %s is not in %s %s yet (released %d minutes ago)\n' "$name" "$repo" "$version" $((age / 60)) >&2
            exit 3
        fi
        printf 'upstream.sh: %s not found (or without a SHA-256) in %s %s; its files: %s\n' \
            "$name" "$repo" "$version" "$(jq -r '[.assets[].name] | join(", ")' <<<"$json")" >&2
        exit 1
    fi
    printf '%s %s %s\n' "$version" "$url" "$sha256"
    exit 0
done
echo "upstream.sh: unknown package: ${1:-}" >&2
exit 1
