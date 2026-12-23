blueprints = custom_target('blueprints',
  input: files('ui/find.blp', 'ui/preferences.blp', 'ui/shortcuts.blp', 'ui/sidebar.blp',
    'ui/window.blp'),
  output: '.',
  command: [find_program('blueprint-compiler'), 'batch-compile', '@OUTPUT@', '@CURRENT_SOURCE_DIR@', '@INPUT@'],
)
gnome.compile_resources(app_id, 'plainmargin.gresource.xml',
  gresource_bundle: true, install: true, install_dir: pkgdatadir, dependencies: blueprints,
  source_dir: [meson.current_build_dir(), meson.current_source_dir()])

configure_file(input: 'plainmargin.in', output: 'plainmargin',
  configuration: {'PYTHON': python.full_path(), 'PKGDATADIR': pkgdatadir, 'APP_ID': app_id},
  install: true, install_dir: get_option('bindir'), install_mode: 'rwxr-xr-x')
install_subdir('plainmargin', install_dir: pkgdatadir, exclude_directories: ['__pycache__',
  'core/__pycache__', 'editor/__pycache__', 'library/__pycache__', 'preview/__pycache__', 'ui/__pycache__'])
