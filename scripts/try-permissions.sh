#!/bin/bash
# Try src/permissions.py with the real sudo, in throwaway containers. Needs Docker; touches nothing of this machine.
# Usage: scripts/try-permissions.sh [image ...]
set -u
cd "$(dirname "$0")/.."
images=("$@")
[ ${#images[@]} -gt 0 ] || images=(debian:12 debian:13 ubuntu:24.04 ubuntu:26.04)
logs=$(mktemp -d)
for image in "${images[@]}"; do
    docker run --rm -v "$PWD/src/permissions.py:/work/permissions.py:ro" -v "$PWD/scripts/try-permissions.py:/work/try.py:ro" "$image" sh -c '
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq >/dev/null 2>&1 && apt-get install -qq -y --no-install-recommends sudo python3 systemd-sysv smartmontools >/dev/null 2>&1 || { echo "FAILED  packages"; exit 1; }
        # Ubuntu has a sudo of its own since 25.10, which comes as a recommended package
        . /etc/os-release; [ "$VERSION_ID" != 26.04 ] || apt-get install -qq -y --no-install-recommends sudo-rs >/dev/null 2>&1
        # Stand-ins, so that what is allowed can really be run
        for program in reboot shutdown systemctl smartctl apt-get; do
            path=$(command -v $program); rm "$path"; printf "#!/bin/sh\nexit 0\n" > "$path"; chmod 755 "$path"
        done
        groupadd -f docker
        useradd -m -G sudo someone && echo "someone:a pass: wörd" | chpasswd
        su someone -c "LC_ALL=C.UTF-8 python3 -I -B /work/try.py"' > "$logs/${image/:/-}" 2>&1 &
done
wait
failed=0
for image in "${images[@]}"; do
    echo "== $image"
    cat "$logs/${image/:/-}"
    grep -q "^all good" "$logs/${image/:/-}" || failed=1
done
rm -r "$logs"
exit $failed
