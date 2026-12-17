#!/usr/bin/env bash
# Install the pinned NemoClaw bundle for the current user without editing shell settings.
set -euo pipefail

if [[ $# == 1 && ( $1 == --help || $1 == -h ) ]]; then
    echo "Usage: bash scripts/install_nemoclaw.sh [--show-path]"
    echo "Install the verified release, or print PATH instructions without downloading."
    exit 0
fi

scripts=$(cd "$(dirname "$0")" && pwd)
pin="$scripts/../src/agent_stack/nemoclaw.version"
tag="v$(<"$pin")"
if [[ ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Expected an exact release number in $pin" >&2
    exit 1
fi
case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) platform=darwin_arm64 ;;
    Linux-x86_64) platform=linux_amd64 ;;
    Linux-aarch64|Linux-arm64) platform=linux_arm64 ;;
    *) echo "Supported hosts are Apple Silicon macOS and x86_64 or ARM64 Linux." >&2; exit 1 ;;
esac

parent="$HOME/.local/opt/nemoclaw"
dest="$parent/$tag"
bundle="dist/$platform"
archive="nemoclaw-$tag-$platform.tar.gz"
release="https://github.com/NVIDIA/NemoClaw/releases/download/$tag"

show_path() {
    printf '\nBash or zsh:\n  export PATH="$HOME/.local/opt/nemoclaw/%s/%s/bin:$PATH"\n' "$tag" "$bundle"
    printf '\nFish:\n  fish_add_path "$HOME/.local/opt/nemoclaw/%s/%s/bin"\n' "$tag" "$bundle"
}

if [[ $# == 1 && "$1" == --show-path ]]; then
    show_path
    exit 0
elif [[ $# != 0 ]]; then
    echo "Usage: bash scripts/install_nemoclaw.sh [--show-path]" >&2
    exit 2
fi

if [[ -e "$dest" || -L "$dest" ]]; then
    echo "Refusing to overwrite $dest. Check the existing installation with:" >&2
    printf '  "%s/bin/nemoclaw" --version\n' "$dest/$bundle" >&2
    exit 1
fi

for tool in curl gh uv awk tar; do
    command -v "$tool" >/dev/null || { echo "Missing required command: $tool" >&2; exit 1; }
done

mkdir -p "$parent"
work=$(mktemp -d "$parent/.install.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
cd "$work"
# Keep public installation independent of the user's GitHub account and curl config.
unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN GH_HOST
export GH_CONFIG_DIR="$work/gh" GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1
verify_provenance() {
    uv run --no-project --no-build --script "$scripts/fetch_attestations.py" "$1" > provenance.jsonl
    gh attestation verify "$1" --repo NVIDIA/NemoClaw --bundle provenance.jsonl
}

curl -q -fL --proto '=https' "$release/SHA256SUMS" -o SHA256SUMS
verify_provenance SHA256SUMS
awk -v name="$archive" '$2 == name {print; n++} END {if (n != 1) exit 1}' SHA256SUMS > selected.sum || {
    echo "Expected exactly one checksum for $archive in SHA256SUMS." >&2
    exit 1
}
printf 'Downloading %s\n' "$archive"
curl -q -fL --proto '=https' "$release/$archive" -o "$archive"
if [[ "$platform" == darwin_arm64 ]]; then
    shasum -a 256 --check selected.sum
else
    sha256sum --check selected.sum
fi
verify_provenance "$archive"

# Verify the extracted CLI before creating the final version directory.
tar -xzf "$archive"
version=$("$bundle/bin/nemoclaw" --version)
if [[ "$version" != "nemoclaw ${tag#v}" ]]; then
    echo "The extracted CLI did not report the expected version $tag." >&2
    exit 1
fi

# Record exactly what came from the verified archive, before publishing it.
# Python setup happens later, so use the same host checksum tools as above.
if [[ "$platform" == darwin_arm64 ]]; then
    checksum=(shasum -a 256)
else
    checksum=(sha256sum)
fi
{
    printf 'agent-toolkit-101 %s %s\n' "$tag" "$platform"
    find dist -type d -print
    find dist -type f -exec "${checksum[@]}" {} +
    find dist -type l -print | while IFS= read -r link; do
        target=$(readlink "$link")
        printf 'link %s -> %s\n' "$link" "$target"
    done
} > .agent-toolkit-101.manifest
mkdir "$dest"
mv dist "$dest/"
mv .agent-toolkit-101.manifest "$dest/"
printf 'Installed %s in %s\n' "$version" "$dest/$bundle"
show_path
