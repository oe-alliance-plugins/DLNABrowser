# Loaded at the start of enigma2: only the settings. ui.py is loaded when the plugin is opened.
from Components.config import ConfigSelection, ConfigSubsection, ConfigText, ConfigYesNo, config
from Plugins.Plugin import PluginDescriptor
from Tools.Directories import SCOPE_PLUGINS, fileExists, resolveFilename

from . import _

config.plugins.dlnabrowser = ConfigSubsection()
config.plugins.dlnabrowser.sort = ConfigSelection(default="server", choices=[
	("server", _("Order of the server")),
	("title", _("Title")),
	("date", _("Date, newest first"))
])
config.plugins.dlnabrowser.covers = ConfigYesNo(default=True)
config.plugins.dlnabrowser.autoplay = ConfigYesNo(default=False)
config.plugins.dlnabrowser.player = ConfigSelection(default="4097", choices=[("4097", _("Default player"))] + ([
	("5001", "GStreamer (ServiceApp)"),
	("5002", "exteplayer3 (ServiceApp)")
] if fileExists(resolveFilename(SCOPE_PLUGINS, "SystemPlugins/ServiceApp/serviceapp.so")) else []))
config.plugins.dlnabrowser.slideshow = ConfigSelection(default="10", choices=[(str(x), _("%d seconds") % x) for x in (3, 5, 10, 15, 20, 30, 60)])
config.plugins.dlnabrowser.repeat = ConfigYesNo(default=True)
config.plugins.dlnabrowser.servers = ConfigText(default="", fixed_size=False)


def main(session, **kwargs):
	from .ui import DLNADeviceBrowser
	session.open(DLNADeviceBrowser)


def Plugins(**kwargs):
	return [PluginDescriptor(name=_("DLNA/uPnP Browser"), description=_("Browse the media servers in the network"), where=PluginDescriptor.WHERE_PLUGINMENU, icon="plugin.png", fnc=main)]
