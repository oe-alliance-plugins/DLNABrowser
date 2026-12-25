from re import search
from setuptools import setup
import setup_translate

pkg = 'Extensions.DLNABrowser'
with open('DLNABrowser/__init__.py', encoding='utf-8') as f:
    version = search(r'__version__ = "([^"]+)"', f.read()).group(1)  # The version is only kept there.

setup(name='enigma2-plugin-extensions-dlnabrowser',
       version=version,
       description="Browses the DLNA/UPnP media servers in the network",
       package_dir={pkg: 'DLNABrowser'},
       packages=[pkg],
       package_data={pkg: ['*.png', '*.xml', 'locale/*/LC_MESSAGES/*.mo']},
       cmdclass=setup_translate.cmdclass,  # for translation
      )
