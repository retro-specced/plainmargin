<img src="data/icons/io.github.retro_specced.Plainmargin.svg" width="96" alt="">

# Plainmargin

A quiet place to write in Markdown on Linux.

Plainmargin shows what you wrote and little else. A thin margin beside the text names titles, lists and quotes as you go, and Focus Mode keeps one sentence or paragraph bright while the rest fades.

![The page with the library open. Titles, quotes and lists are named in the margin.](docs/library.png)

| Focus Mode | Preview |
|---|---|
| ![One sentence is bright and the rest is faded](docs/focus.png) | ![The page beside its preview](docs/preview.png) |

## What it does

- Styles Markdown as you type and saves exactly the characters you wrote.
- Focus Mode by sentence or paragraph, with typewriter scrolling if you like it.
- Saves by itself. Pages you haven't named yet are kept as drafts, listed at the top of the library.
- Keeps a copy of each file as it was before your changes, for 30 days, under **Earlier Versions** in the menu.
- Notices when another program changes the open file, and never overwrites that version without asking.
- Checks spelling in the language you pick and leaves code and web addresses alone. Right-click a marked word for suggestions.
- Lists the folders you choose in a sidebar, and searches names, headings and text in all of them at once.
- Shows a preview beside the page that scrolls along with it, and exports to PDF or a single HTML file.
- Has no accounts and no tracking, and makes no network requests. Pictures on the web are not loaded, so opening a page never tells anyone that you did.

## Install or update it on Fedora 45

```
sudo dnf install https://github.com/retro-specced/plainmargin/releases/download/v0.2.0/plainmargin-0.2.0-1.fc45.noarch.rpm
```

Plainmargin will then be in your app menu. It does not update by itself, so look at the [releases](https://github.com/retro-specced/plainmargin/releases) for new versions. To remove it, run `sudo dnf remove plainmargin`. Your writing stays where it is.

The package is not signed. Each release lists its SHA-256 checksum, if you want to check the download.

## Spelling in other languages

Plainmargin uses the dictionaries installed on your computer, and English comes with the package. For another language, install its dictionary, such as `sudo dnf install hunspell-fr`, start Plainmargin again and choose the language in Preferences.

## Run it from source on Fedora

```
sudo dnf install meson blueprint-compiler gtk4-devel libadwaita-devel gtksourceview5 webkitgtk6.0 libspelling hunspell-en \
  python3-gobject python3-markdown-it-py python3-mdit-py-plugins \
  ibm-plex-mono-fonts ibm-plex-sans-fonts
./run
```

This builds into the project folder and installs nothing else.

## Tests

```
pytest
./run --build-only
tests/ui/run.sh python3 "$PWD/tests/ui/widgets.py"
tests/ui/run.sh python3 "$PWD/tests/ui/app.py" /tmp/plainmargin-pictures
tests/ui/run.sh python3 "$PWD/tests/ui/preview.py" /tmp/plainmargin-pictures
```

The interface tests need `kwin_wayland` and run on a hidden display with their own data.

## Licence

GPL-3.0-or-later. The page is set in IBM Plex, which is installed as a separate package.
