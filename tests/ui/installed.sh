#!/bin/sh
# Install a built package in a throwaway container and try it there.
#   tests/ui/installed.sh dist/plainmargin-0.1.0-1.fc45.noarch.rpm
# Nothing on this computer is changed, and other containers are left alone.
set -eu
RPM="$(realpath "$1")"
HERE="$(dirname "$(realpath "$0")")"
exec docker run --rm --name "plainmargin-test-$$" --memory 4g \
  -v "$RPM:/work/plainmargin.rpm:ro,z" -v "$HERE/installed.py:/work/installed.py:ro,z" \
  "registry.fedoraproject.org/fedora:${FEDORA:-45}" sh -euc '
    dnf -y -q install /work/plainmargin.rpm > /tmp/dnf.log 2>&1 || { tail -20 /tmp/dnf.log; exit 1; }
    rpm -V plainmargin && echo "installed files are intact"
    rpm -q plainmargin gtksourceview5 webkitgtk6.0 python3-markdown-it-py ibm-plex-mono-fonts
    dnf -y -q install weston dbus-daemon desktop-file-utils > /tmp/dnf.log 2>&1 || { tail -20 /tmp/dnf.log; exit 1; }
    useradd -m writer
    # The web sandbox needs rights a container does not give. Only for this test.
    exec runuser -u writer -- env WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 XDG_RUNTIME_DIR=/home/writer/run \
      GDK_BACKEND=wayland GSK_RENDERER=cairo WAYLAND_DISPLAY=test GSETTINGS_BACKEND=memory sh -euc "
        cd; mkdir -m 700 run
        weston --backend=headless --socket=test --idle-time=0 > weston.log 2>&1 &
        sleep 2
        dbus-run-session -- python3 /work/installed.py"'
