"""Build Windows/Wine EXEs and native Linux ZIPs with the portable installer.

Use a reviewed payload snapshot and the official embedded Python runtime:

  python tools/build_installers.py --base-payload-dir <reviewed payloads> \
    --runtime-zip <python-3.13.17-embed-win32.zip> --output <new output folder>

See installer/LINUX.md. No game files or voices are included.
"""
from build_portable_installers import main

if __name__ == '__main__':
    main()
