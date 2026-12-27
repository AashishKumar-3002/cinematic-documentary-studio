#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cache="$root/.cache/forma"
revision=69f0825a118a519257e09b38261cd80d39f4ec34
archive="$cache/jolteon-$revision.tar.gz"
source_url="https://codeload.github.com/wrong-nebula/jolteon/tar.gz/$revision"

mkdir -p "$cache"
if [[ ! -f "$archive" ]]; then
    curl --fail --silent --show-error --location --retry 2 "$source_url" -o "$archive.part"
    mv "$archive.part" "$archive"
fi
digest=77a40fbeca581be456ad263a3611985f37414a932fe11d15b7acae3adceffd76
if command -v sha256sum >/dev/null; then
    actual="$(sha256sum "$archive" | cut -d ' ' -f 1)"
else
    actual="$(shasum -a 256 "$archive" | cut -d ' ' -f 1)"
fi
[[ "$actual" == "$digest" ]] || { echo "Jolteon archive hash mismatch" >&2; exit 1; }
tar -xzf "$archive" -C "$cache"

export RUSTUP_HOME="$cache/rustup"
export RUSTUP_NO_UPDATE_CHECK=1
rustup toolchain install 1.88.0 --profile minimal --no-self-update
export CARGO_TARGET_DIR="$cache/jolteon-build"
export RUSTUP_TOOLCHAIN=1.88.0
cargo_bin="$(rustup which cargo)"
export RUSTC="$(rustup which rustc)"
export CARGO_HOME="$cache/cargo"
"$cargo_bin" build --release --locked --manifest-path "$cache/jolteon-$revision/Cargo.toml" --bin jolteon
"$CARGO_TARGET_DIR/release/jolteon" --help | sed -n '1p'
