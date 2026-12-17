#!/usr/bin/env bash
# Bash 3.2 compatible. Run before installing uv or creating a project environment.
set -u
export LC_ALL=C
usage() {
    echo "Usage: bash scripts/preflight_checks.sh [--engine docker|podman] [--context NAME | --socket unix:///PATH] [--engine-only] [--json]"
    echo "Check the host before installation. Prefer Docker, or use Podman alone on Linux."
    echo "Use --context for Docker. Pair a Podman --socket with --engine podman."
}
invalid() { usage >&2; exit 2; }
engine= context= socket= json=no engine_only=no
while (( $# )); do
    case "$1" in
        --engine|--context|--socket)
            [[ -n ${2:-} && $2 != -* ]] || invalid
            case "$1" in
                --engine) engine=$2 ;;
                --context) context=$2 ;;
                --socket) socket=$2 ;;
            esac
            shift 2 ;;
        --json) json=yes; shift ;;
        --engine-only) engine_only=yes; shift ;;
        --help|-h) usage; exit 0 ;;
        *) invalid ;;
    esac
done
have() { command -v "$1" >/dev/null 2>&1; }
os=$(uname -s)
arch=$(uname -m)
docker_cli=missing podman_cli=missing
if have docker; then docker_cli=found; fi
if have podman; then podman_cli=found; fi
if [[ -z $engine ]]; then
    engine=docker
    if [[ $os == Linux && -z $socket && -z $context && $docker_cli == missing && $podman_cli == found ]]; then
        engine=podman
    fi
fi
[[ $engine == docker || $engine == podman ]] || invalid
[[ -z $context || ( $engine == docker && -z $socket ) ]] || invalid
cd "$(dirname "$0")/.." || exit 1

failed=0 warned=0 separator=
if [[ $json == yes ]]; then printf '{"engine":"%s","checks":[' "$engine"; fi
# Messages contain only fixed guidance and validated numbers. Never relay tool output,
# credentials, paths or arbitrary input to stdout.
report() {
    if [[ $1 == FAIL ]]; then failed=1; fi
    if [[ $1 == WARN ]]; then warned=1; fi
    if [[ $json == yes ]]; then
        printf '%s{"status":"%s","check":"%s","message":"%s"}' "$separator" "$1" "$2" "$3"
        separator=,
    else
        local color= reset=
        if [[ -t 1 && -z ${NO_COLOR:-} && ${TERM:-} != dumb ]]; then
            case "$1" in
                PASS) color=$'\033[32m' ;;
                WARN) color=$'\033[33m' ;;
                FAIL) color=$'\033[31m' ;;
            esac
            reset=$'\033[0m'
        fi
        printf '%s%-4s%s  %-16s %s\n' "$color" "$1" "$reset" "$2" "$3"
    fi
}
check_tool() {
    if have "$1"; then report PASS "$1" "Found"
    else report FAIL "$1" "$2"; fi
}
host_checks() {
    local guide checksum tool free site listeners port libc
    case "$os-$arch" in
        Darwin-arm64) checksum=shasum; guide=docs/mac.md ;;
        Linux-x86_64|Linux-aarch64|Linux-arm64)
            checksum=sha256sum
            guide=docs/ubuntu.md
            [[ $engine != podman ]] || guide=docs/podman.md
            libc=$(getconf GNU_LIBC_VERSION 2>/dev/null)
            if [[ $libc =~ ^glibc[[:space:]]([0-9]+)\.([0-9]+) ]] &&
                (( BASH_REMATCH[1] > 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] >= 35) )); then
                report PASS glibc "glibc 2.35 or newer"
            else report FAIL glibc "Use Ubuntu 24.04 or newer with glibc 2.35+."; fi ;;
        *) report FAIL platform "Use Apple Silicon macOS or x86_64/ARM64 Linux. See docs/getting-started.md."
           return ;;
    esac
    report PASS platform "Supported NemoClaw bundle architecture"
    if (( EUID == 0 )); then report FAIL account "Run as a regular user without sudo."
    elif [[ ! -d ${HOME:-} || ! -w ${HOME:-} || ! -w . ]]; then
        report FAIL account "Use a writable home directory and checkout owned by your login user."
    else report PASS account "Regular user with a writable home and checkout"; fi
    report PASS bash "Running in Bash"
    for tool in git uv; do
        if "$tool" --version >/dev/null 2>&1; then report PASS "$tool" "Available on PATH"
        else report FAIL "$tool" "Install $tool or fix PATH using $guide. Retry $tool --version."; fi
    done
    for tool in curl tar awk "$checksum"; do
        check_tool "$tool" "Install $tool using the host setup in $guide."
    done
    if [[ -n ${SSH_CONNECTION:-} ]] && ! have tmux; then
        report WARN tmux "Install tmux for persistent SSH sessions. See docs/remote.md."
    fi
    if gh attestation verify --help >/dev/null 2>&1; then
        report PASS gh "GitHub CLI supports attestation verification"
        if GH_PROMPT_DISABLED=1 gh auth status --hostname github.com >/dev/null 2>&1; then
            report PASS github "Signed in to github.com"
        else report WARN github "Before downloading the bundle run gh auth login --hostname github.com --web."; fi
    else report FAIL gh "Install or upgrade GitHub CLI for gh attestation verify. See $guide."; fi

    free=$(df -Pk . 2>/dev/null | awk 'NR==2 {print $4}' 2>/dev/null)
    if [[ $free =~ ^[0-9]+$ ]] && (( free >= 40*1024*1024 )); then
        report PASS disk "At least 40 GiB free on checkout filesystem"
    else report WARN disk "Check df -h . and allow about 40 GiB for images and caches."; fi
    for site in github.com api.github.com release-assets.githubusercontent.com pypi.org files.pythonhosted.org ghcr.io registry-1.docker.io quay.io integrate.api.nvidia.com; do
        have curl || break
        if curl -q -sI --max-time 5 "https://$site/" >/dev/null 2>&1; then
            report PASS "$site" "HTTPS reachable"
        else report WARN "$site" "Check DNS, proxy, TLS and outbound HTTPS before download or inference."; fi
    done
    if have ss; then listeners=$(ss -H -ltn 2>/dev/null)
    elif have lsof; then listeners=$(lsof -nP -iTCP -sTCP:LISTEN 2>/dev/null)
    else report WARN ports "Check TCP ports 8090, 8642 and 17671 manually."; return; fi
    for port in 8090 8642 17671; do
        if grep -Eq ":${port}([[:space:]]|$)" <<< "$listeners"; then
            report WARN "port-$port" "Already listening. Identify the owner before starting another stack."
        else report PASS "port-$port" "No visible listener"; fi
    done
}

podman_network() {
    check_tool pasta "Install the passt package. See docs/podman.md."
    if ! have ip; then report FAIL ip "Install iproute2 using docs/podman.md."; return; fi
    if ! have awk; then report FAIL ipv4 "Install awk and rerun the network checks."; return; fi
    local dev
    dev=$(ip -4 route show default 2>/dev/null | awk 'NR==1 {for(i=1;i<NF;i++) if($i=="dev") print $(i+1)}')
    if [[ -n $dev ]] && ip -o -4 addr show dev "$dev" 2>/dev/null |
        grep -Eq 'inet (10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)'; then
        report PASS ipv4 "Private IPv4 on the default-route interface"
    else report FAIL ipv4 "Install iproute2 and use a host with private IPv4 on its default interface. See docs/podman.md."; fi
}

engine_checks() {
    local info version cpus memory store rootless network
    if [[ $docker_cli == missing && $podman_cli == missing ]]; then
        report FAIL engines "Docker and Podman are missing. Install one engine using docs/install.md#fix-missing-prerequisites."
        return
    fi
    report PASS engines "Docker CLI $docker_cli, Podman CLI $podman_cli. Checking $engine."
    if [[ $engine == docker ]]; then
        if [[ $docker_cli == missing ]]; then report FAIL docker "Install Docker CLI and Engine. See docs/mac.md or docs/ubuntu.md."; return; fi
        if docker buildx version >/dev/null 2>&1; then report PASS buildx "Docker Buildx available"
        else report FAIL buildx "Install docker-buildx-plugin on Ubuntu. On Mac see docs/mac.md#fix-buildx-discovery or repair Docker Desktop."; fi
        if [[ -z $socket ]]; then
            if [[ -n $context ]]; then
                socket=$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}' 2>/dev/null)
                if [[ -z $socket ]]; then
                    report FAIL context "Context unavailable. Check docker context ls or create the profile in docs/mac.md."
                    return
                fi
            elif [[ -n ${DOCKER_HOST:-} ]]; then socket=$DOCKER_HOST
            else socket=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null); fi
        fi
    else
        if [[ $os != Linux ]]; then report FAIL podman "Use native Linux for Podman or Docker on macOS."; return; fi
        if [[ $podman_cli == missing ]]; then report FAIL podman "Install Podman 5+ using docs/podman.md."; return; fi
        podman_network
        socket=${socket:-unix:///run/user/$UID/podman/podman.sock}
    fi
    if [[ $socket != unix:///?* ]]; then
        report FAIL socket "Choose a local Unix socket. Check docker context ls or the rootless Podman user service."
        return
    fi
    if [[ $engine == docker ]]; then
        if ! info=$(docker --host "$socket" info --format '{{.ServerVersion}}|{{.NCPU}}|{{.MemTotal}}|{{json .DriverStatus}}' 2>/dev/null); then
            report FAIL socket "Start the selected engine. Check docker context ls and rerun with --context NAME for a different engine."
            if [[ -z $context && $os == Darwin ]] && docker context inspect colima-toolkit >/dev/null 2>&1; then
                report WARN colima "If you use the toolkit profile, run bash scripts/preflight_checks.sh --context colima-toolkit."
            fi
            return
        fi
        IFS='|' read -r version cpus memory store <<< "$info"
        if [[ $version =~ ^([0-9]+)\. ]] && (( BASH_REMATCH[1] >= 28 )); then
            report PASS docker "Docker Engine ${BASH_REMATCH[1]} meets the 28+ requirement"
        else report FAIL docker "Upgrade the Docker server to Engine 28 or newer."; fi
        if [[ $store == *containerd.snapshotter* ]]; then report PASS storage "Containerd snapshotter detected"
        else report WARN storage "Check digest retention during build. See docs/operations.md#troubleshooting."; fi
    else
        if ! info=$(podman --url "$socket" info --format '{{.Version.Version}}|{{.Host.CPUs}}|{{.Host.MemTotal}}|{{.Host.Security.Rootless}}|{{.Host.RootlessNetworkCmd}}' 2>/dev/null); then
            report FAIL socket "Run systemctl --user enable --now podman.socket and check Podman 5+ in docs/podman.md."
            return
        fi
        IFS='|' read -r version cpus memory rootless network <<< "$info"
        if [[ $version =~ ^([0-9]+)\. && $rootless == true && $network == pasta ]] && (( BASH_REMATCH[1] >= 5 )); then
            report PASS podman "Rootless Podman 5+ with pasta"
        else report FAIL podman "Use a rootless Podman 5+ API with pasta networking. See docs/podman.md."; fi
    fi
    # Allow for guest OS overhead on a VM configured with 8 GiB.
    if [[ $cpus =~ ^[0-9]+$ && $memory =~ ^[0-9]+$ ]]; then
        local mib=$((memory / 1024 / 1024))
        if (( cpus >= 4 && mib >= 7680 )); then
            report PASS resources "Engine sees $cpus CPUs and $mib MiB RAM"
        else report WARN resources "Engine sees $cpus CPUs and $mib MiB RAM. Plan for 4 CPUs and 8 GiB."; fi
    else report WARN resources "Check engine or VM allocation. Plan for 4 CPUs and 8 GiB RAM."; fi
}
if [[ $engine_only == no ]]; then host_checks; fi
engine_checks
if [[ $json == yes ]]; then printf '],"exit_code":%d}\n' "$failed"
elif (( failed )); then echo "Fix the failures and rerun this check before installing. See docs/install.md#fix-missing-prerequisites."
elif (( warned )); then echo "Required checks passed. Review warnings before continuing."
elif [[ $engine_only == yes ]]; then echo "Engine checks passed."
else echo "Preflight passed. Continue with docs/install.md#install-nemoclaw."; fi
exit "$failed"
