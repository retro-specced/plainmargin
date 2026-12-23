project('plainmargin', version: '0.1.0', meson_version: '>= 1.1')

app_id = 'io.github.retro_specced.Plainmargin'
gnome = import('gnome')
python = import('python').find_installation('python3', modules: ['gi', 'markdown_it', 'mdit_py_plugins'])

dependency('gtk4', version: '>= 4.18')
dependency('libadwaita-1', version: '>= 1.8')

pkgdatadir = get_option('prefix') / get_option('datadir') / meson.project_name()

subdir('data')
subdir('src')

pytest = find_program('pytest', 'pytest-3', required: false)
if pytest.found()
  test('unit', pytest, args: ['-q', meson.project_source_root() / 'tests'],
    env: {'PYTHONPATH': meson.project_source_root() / 'src'})
endif

gnome.post_install(
  glib_compile_schemas: true,
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
