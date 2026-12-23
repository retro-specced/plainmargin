#!/bin/sh
# Install a built package on a clean Fedora, in a container, and try it there.
#   tests/ui/installed.sh dist/plainmargin-0.2.0-1.fc45.noarch.rpm
# Nothing on this computer is changed, and other containers are left alone. The
# image is kept so that another try is quick: docker rmi plainmargin-test
set -eu
RPM="$(realpath "$1")"
HERE="$(dirname "$(realpath "$0")")"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cp "$RPM" "$WORK/plainmargin.rpm"
cat > "$WORK/Dockerfile" <<DOCKER
FROM registry.fedoraproject.org/fedora:${FEDORA:-45}
COPY plainmargin.rpm /work/
RUN --mount=type=cache,target=/var/cache/libdnf5 dnf -y --setopt=keepcache=1 install /work/plainmargin.rpm && rpm -V plainmargin
# Before anything else is installed, so that a missing dependency shows.
RUN python3 -c "import gi, markdown_it, mdit_py_plugins; [gi.require_version(*v) for v in \
  (('Gtk', '4.0'), ('Adw', '1'), ('GtkSource', '5'), ('WebKit', '6.0'), ('Spelling', '1'))]; \
  from gi.repository import Adw, Gtk, GtkSource, Spelling, WebKit"
RUN --mount=type=cache,target=/var/cache/libdnf5 dnf -y --setopt=keepcache=1 install weston dbus-daemon
RUN useradd -m writer
USER writer
WORKDIR /home/writer
DOCKER
docker build --progress=plain -t plainmargin-test "$WORK"
echo "installs on a clean Fedora: True"
# The web sandbox needs rights that a container does not give. Only for this test.
docker run --rm --name "plainmargin-test-$$" --memory 4g --network none \
  -v "$HERE/installed.py:/work/installed.py:ro,z" \
  -e WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 -e XDG_RUNTIME_DIR=/home/writer/run -e GDK_BACKEND=wayland \
  -e GSK_RENDERER=cairo -e WAYLAND_DISPLAY=test -e GSETTINGS_BACKEND=memory plainmargin-test sh -euc '
    mkdir -m 700 run
    weston --backend=headless --socket=test --idle-time=0 > weston.log 2>&1 &
    sleep 2
    timeout 90 dbus-run-session -- python3 /work/installed.py || { code=$?; tail -5 weston.log; exit $code; }'
