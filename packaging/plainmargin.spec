Name:           plainmargin
Version:        0.2.0
Release:        1%{?dist}
Summary:        A quiet place to write in Markdown
License:        GPL-3.0-or-later
URL:            https://github.com/retro-specced/plainmargin
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  meson >= 1.1
BuildRequires:  blueprint-compiler
BuildRequires:  pkgconfig(gtk4) >= 4.18
BuildRequires:  pkgconfig(libadwaita-1) >= 1.8
BuildRequires:  glib2-devel
BuildRequires:  python3-devel
BuildRequires:  python3-gobject
BuildRequires:  python3-markdown-it-py
BuildRequires:  python3-mdit-py-plugins
BuildRequires:  python3-pytest
BuildRequires:  desktop-file-utils
BuildRequires:  appstream

Requires:       gtk4 >= 4.18
Requires:       libadwaita >= 1.8
Requires:       gtksourceview5
Requires:       libspelling
Requires:       webkitgtk6.0
Requires:       hicolor-icon-theme
Requires:       python3-gobject
Requires:       python3-markdown-it-py
Requires:       python3-mdit-py-plugins
Requires:       ibm-plex-mono-fonts
Requires:       ibm-plex-sans-fonts
# Spelling uses any dictionary that is installed. This is only a start.
Recommends:     hunspell-en

%description
Plainmargin is a writing app for plain text and Markdown. The page shows what
you wrote and little else, with a margin that names titles, lists and quotes as
you go. Focus Mode keeps one sentence or paragraph bright and fades the rest.

%prep
%autosetup

%build
%meson
%meson_build

%install
%meson_install
# Meson may find python3 through /usr/sbin, which no package provides.
%py3_shebang_fix %{buildroot}%{_bindir}/%{name}
%py_byte_compile %{python3} %{buildroot}%{_datadir}/%{name}

%check
%meson_test

%files
%license LICENSE
%doc README.md
%{_bindir}/plainmargin
%{_datadir}/plainmargin/
%{_datadir}/applications/io.github.retro_specced.Plainmargin.desktop
%{_datadir}/metainfo/io.github.retro_specced.Plainmargin.metainfo.xml
%{_datadir}/glib-2.0/schemas/io.github.retro_specced.Plainmargin.gschema.xml
%{_datadir}/icons/hicolor/*/apps/io.github.retro_specced.Plainmargin*.svg

%changelog
* Thu Dec 24 2026 Gerald Castillo - 0.2.0-1
- Check spelling, with suggestions in the right-click menu

* Thu Dec 24 2026 Gerald Castillo - 0.1.0-1
- First version
