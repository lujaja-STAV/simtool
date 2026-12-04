# Visual theme (example)

Copy this folder as `branding/` next to `simtool.exe` (or set the environment variable `SIMTOOL_BRANDING` to its
path) and edit `theme.json`:

- `product_name`, `company`, `tagline`: texts of the header and of «About».
- `colors`: colours in hexadecimal; those you leave out keep their default value.
- `logo`: file name of the logo inside the folder (SVG or PNG, transparent background, meant to sit on the
  `header_bg` colour).

The Settings page overrides this folder. Logos are never stored in the repository.
