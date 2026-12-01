#!/bin/sh
set -eu

base=https://pamphagos.github.io/downloads/host
key_sha256=a7df0dc5493fcbc38ad2df2e0840023bff790350a5a623074f0ab4c744e588ee
case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64) arch=arm64 ;;
    *) echo "Pamphagos has no host release for architecture $(uname -m)." >&2; exit 1 ;;
esac
for tool in curl gpg sha256sum sed tar systemctl; do
    command -v "$tool" >/dev/null 2>&1 || { echo "Pamphagos installer needs $tool." >&2; exit 1; }
done
if [ "$(command -v pamphagos || true)" = /usr/bin/pamphagos ]; then
    echo 'The shell resolves pamphagos to /usr/bin/pamphagos. Remove the APT package or put ~/.local/bin before /usr/bin in PATH.' >&2
    exit 1
fi

umask 077
tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT HUP INT TERM
fetch() {
    curl -fsSL --retry 2 --connect-timeout 10 --max-time 120 "$1" -o "$2"
}
fetch "$base/latest.json" "$tmpdir/latest.json"
fetch "$base/latest.json.asc" "$tmpdir/latest.json.asc"
fetch "$base/release-key.asc" "$tmpdir/release-key.asc"
printf '%s  %s\n' "$key_sha256" "$tmpdir/release-key.asc" | sha256sum --check --status || { echo 'Pamphagos release signing key mismatch.' >&2; exit 1; }
gpg --batch --quiet --homedir "$tmpdir" --import "$tmpdir/release-key.asc"
gpg --batch --quiet --no-auto-key-retrieve --homedir "$tmpdir" --verify "$tmpdir/latest.json.asc" "$tmpdir/latest.json" || { echo 'Pamphagos host release manifest signature is invalid.' >&2; exit 1; }

file=$(sed -n "s/.*\"$arch\":{\"file\":\"\([^\"]*\)\".*/\1/p" "$tmpdir/latest.json")
digest=$(sed -n "s/.*\"$arch\":{\"file\":\"[^\"]*\",\"sha256\":\"\([^\"]*\)\".*/\1/p" "$tmpdir/latest.json")
case "$file" in
    pamphagos-host_*.tar.gz) ;;
    *) echo 'Invalid archive name in signed manifest.' >&2; exit 1 ;;
esac
case "$file" in
    *[!a-zA-Z0-9.+_-]*) echo 'Invalid archive name in signed manifest.' >&2; exit 1 ;;
esac
case "$digest" in
    *[!0-9a-f]*) echo 'Invalid archive hash in signed manifest.' >&2; exit 1 ;;
esac
[ "${#digest}" -eq 64 ] || { echo 'Invalid archive hash in signed manifest.' >&2; exit 1; }
fetch "$base/archives/$file" "$tmpdir/$file"
printf '%s  %s\n' "$digest" "$tmpdir/$file" | sha256sum --check --status || { echo "Pamphagos archive checksum mismatch: $file" >&2; exit 1; }
mkdir "$tmpdir/archive"
tar -xzf "$tmpdir/$file" -C "$tmpdir/archive"
sh "$tmpdir/archive/install-archive.sh" "$tmpdir/$file"
systemctl --user enable --now pamphagos.service
systemctl --user enable pamphagos-autostart.service
printf '%s\n' 'Pamphagos is installed. Run pamphagos check-updates to inspect host and image versions.'
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) printf '%s\n' 'Add ~/.local/bin to your PATH to use the pamphagos command.' ;;
esac
