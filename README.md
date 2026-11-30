# MatrixV3 Kodi repository

Kodi repository for the **MatrixV3** video add-on (`plugin.video.matrixv3`).

## Install

1. In Kodi: Settings > File manager > Add source, enter
   `https://bassemhelal18.github.io/matrixv3-repo/zips/` and name it `matrixv3`.
2. Settings > Add-ons > Install from zip file > `matrixv3` > `repository.matrixv3` >
   `repository.matrixv3-1.0.1.zip`.
3. Add-ons > Install from repository > MatrixV3 Repository > Video add-ons > MatrixV3 > Install.

If Kodi asks, allow installing from unknown sources (Settings > System > Add-ons).
The repository also lists the ResolveURL repository (Gujal00/smrzips), because MatrixV3 depends on
`script.module.resolveurl`. It installs automatically.

Alternative to step 1-2: download the repository zip from the `zips/repository.matrixv3/` folder and
use Install from zip file.

## Requirements

- Kodi 19 (Matrix) or newer (Python 3).
- `script.module.resolveurl` (installed automatically).
- Optional: `service.upnext`, `script.module.qrcode`.

## Updates

Kodi checks `zips/addons.xml` and `zips/addons.xml.md5` in this repo. A new version appears under
Add-ons > My add-ons after the repository index is regenerated.

## Repository layout

    zips/
      addons.xml                 index Kodi reads (generated)
      addons.xml.md5             checksum of addons.xml (generated)
      plugin.video.matrixv3/     add-on zips
      repository.matrixv3/       repository add-on zip
    .github/workflows/           publishing workflow

## Publishing a new version (maintainer)

1. Add the new `plugin.video.matrixv3-X.Y.Z.zip` to `zips/plugin.video.matrixv3/`.
2. Run the "publish-index" workflow from the Actions tab (use dry run first).

## Reporting problems

Open an issue and include the Kodi version, the add-on version and the log (Settings > System >
Logging > enable debug, then reproduce).

## Disclaimer

This repository hosts add-on packages only. It does not host, store or distribute any media.
The user is responsible for how they use the add-on and for complying with the laws that apply to them.

## License

GPL-3.0-only. See [LICENSE](LICENSE).
