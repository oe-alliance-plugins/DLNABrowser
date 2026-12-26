# The screens, loaded when the plugin is opened.
from enigma import BT_KEEP_ASPECT_RATIO, BT_SCALE, RT_HALIGN_LEFT, RT_VALIGN_CENTER, eListboxPythonMultiContent, eTimer, gFont, getDesktop
from twisted.internet import reactor
from twisted.internet.threads import deferToThread

from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.MultiContent import MultiContentEntryPixmapAlphaBlend, MultiContentEntryText
from Components.Pixmap import Pixmap
from Components.Sources.StaticText import StaticText
from Screens.HelpMenu import HelpableScreen
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.Setup import Setup
from Screens.VirtualKeyBoard import VirtualKeyBoard
from skin import fonts, parameters
from Tools.Directories import SCOPE_CURRENT_SKIN, resolveFilename
from Tools.LoadPixmap import LoadPixmap

from . import PluginLanguageDomain, _, __version__, ngettext
from .player import DLNAImageViewer, DLNAMoviePlayer, DLNAMusicPlayer, PictureLoader, service
from .upnp import FOLDER, MOVIE, MUSIC, PICTURE, UpnpError, discovery


class EntryList(MenuList):
	"""A list with an icon and a text in each row. It looks like the file lists of the skin."""

	ICONS = {FOLDER: "directory", MOVIE: "movie", MUSIC: "music", PICTURE: "picture"}

	def __init__(self):
		MenuList.__init__(self, [], content=eListboxPythonMultiContent)
		factor = getDesktop(0).size().height() / 720  # Only for skins without own values.
		font = fonts.get("FileList", ("Regular", int(20 * factor), int(26 * factor)))
		self.l.setFont(0, gFont(font[0], font[1]))
		self.l.setItemHeight(font[2])
		self.height = font[2]
		self.icon = parameters.get("FileListIcon", (int(10 * factor), int(3 * factor), int(20 * factor), int(20 * factor)))
		self.name = parameters.get("FileListName", (int(40 * factor), 0, int(900 * factor), font[2]))
		self.icons = {kind: LoadPixmap(resolveFilename(SCOPE_CURRENT_SKIN, f"extensions/{name}.png")) for kind, name in self.ICONS.items()}
		self.entries = []

	def row(self, entry, kind, text):
		x, y, width, height = self.icon
		result = [entry]
		if self.icons.get(kind):
			result.append(MultiContentEntryPixmapAlphaBlend(pos=(x, y), size=(width, height), png=self.icons[kind], flags=BT_SCALE | BT_KEEP_ASPECT_RATIO))
		x, y, width, height = self.name
		result.append(MultiContentEntryText(pos=(x, 0), size=(max(width, self.width() - x), self.height), font=0, flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=text))
		return result

	def width(self):
		return self.instance.size().width() if self.instance else 0

	def setEntries(self, entries, selected=None):
		"""entries: (entry, kind, text)"""
		self.entries = [x[0] for x in entries]
		self.setList([self.row(*x) for x in entries])
		self.moveToIndex(self.entries.index(selected) if selected in self.entries else 0)

	def current(self):
		index = self.getSelectedIndex()
		return self.entries[index] if 0 <= index < len(self.entries) else None


class DLNAScreen(Screen, HelpableScreen):
	"""What the lists of the servers and of the files have in common."""

	isClosed = True  # Enigma2 clears the attributes of a closed screen, then this one is seen.

	def __init__(self, session):
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.isClosed = False
		self["cover"] = Pixmap()
		self["details"] = Label()
		self["key_menu"] = StaticText(_("MENU"))
		self["key_info"] = StaticText(_("INFO"))
		self["commonActions"] = HelpableActionMap(self, ["MenuActions", "InfoActions"], {
			"menu": (self.openSetup, _("Settings")),
			"info": (self.openAbout, _("About the DLNA Browser"))
		}, prio=-1)
		self.cover = PictureLoader(self, "cover")
		self.coverUrl = ""
		self.coverTimer = eTimer()
		self.coverTimer.callback.append(self.loadCover)
		self.onClose.append(self.coverTimer.stop)

	def showDetails(self, text, cover):
		self["details"].setText(text)
		self.coverUrl = cover if config.plugins.dlnabrowser.covers.value else ""
		self.coverTimer.start(200, True)  # Not for every entry while scrolling.

	def loadCover(self):
		self.cover.show(self.coverUrl)

	def openSetup(self):
		self.session.openWithCallback(self.setupClosed, DLNABrowserSetup)

	def setupClosed(self, *args):
		"""The settings can have changed."""

	def openAbout(self):
		self.session.open(DLNABrowserAbout, self.servers)

	def showMessage(self, text, kind=MessageBox.TYPE_INFO):
		self.session.open(MessageBox, text, kind, timeout=10)

	def logFailure(self, failure):
		print(f"[DLNABrowser] {failure.getTraceback()}")


class DLNADeviceBrowser(DLNAScreen):
	skin = """
	<screen name="DLNADeviceBrowser" position="center,center" size="1000,560" resolution="1280,720" title="Device Browser">
		<widget name="devicelist" position="20,20" size="620,440" scrollbarMode="showOnDemand" />
		<widget name="cover" position="740,20" size="160,160" alphatest="blend" />
		<widget name="details" position="660,200" size="320,260" font="Regular;18" />
		<widget name="status" position="20,470" size="700,28" font="Regular;20" valign="center" />
		<widget source="key_menu" render="Label" position="780,470" size="90,28" font="Regular;18" halign="right" valign="center" />
		<widget source="key_info" render="Label" position="890,470" size="90,28" font="Regular;18" halign="right" valign="center" />
		<eLabel position="20,548" size="230,4" backgroundColor="#c00000" />
		<eLabel position="263,548" size="230,4" backgroundColor="#00a000" />
		<eLabel position="506,548" size="230,4" backgroundColor="#c0a000" />
		<widget source="key_red" render="Label" position="20,513" size="230,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="263,513" size="230,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="506,513" size="230,32" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session):
		DLNAScreen.__init__(self, session)
		self.setTitle(_("DLNA/uPnP Browser"))
		self.servers = []
		self.searching = False
		self.usedServers = config.plugins.dlnabrowser.servers.value
		self["devicelist"] = EntryList()
		self["devicelist"].onSelectionChanged.append(self.selectionChanged)
		self["status"] = Label()
		self["key_red"] = StaticText(_("Close"))
		self["key_green"] = StaticText(_("Search again"))
		self["key_yellow"] = StaticText(_("Settings"))
		self["key_blue"] = StaticText()
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions"], {
			"ok": (self.openServer, _("Show the files of the server")),
			"cancel": (self.close, _("Close")),
			"red": (self.close, _("Close")),
			"green": (self.search, _("Search again")),
			"yellow": (self.openSetup, _("Settings"))
		}, prio=-1)
		self.onLayoutFinish.append(self.search)

	def search(self):
		if self.searching:
			return
		self.searching = True
		self.servers = []
		self.showServers()
		self["status"].setText(_("Searching for media servers..."))
		deferToThread(discovery.run, lambda server: reactor.callFromThread(self.found, server), config.plugins.dlnabrowser.servers.value).addBoth(self.searched)

	def found(self, server):
		if not self.isClosed:
			self.servers.append(server)
			self.servers.sort(key=lambda x: x.name.lower())
			self.showServers()

	def searched(self, result):
		if isinstance(result, int):
			count = result
		else:
			count = 0
			self.logFailure(result)
		if not self.isClosed:
			self.searching = False
			if count:
				self["status"].setText(ngettext("%d media server found", "%d media servers found", count) % count)
			else:
				self["status"].setText(_("No media server found. Is it switched on and in the same network?"))

	def showServers(self):
		selected = self["devicelist"].current() if self["devicelist"].getSelectedIndex() > 0 else None  # Not moved yet: stay at the top.
		self["devicelist"].setEntries([(x, FOLDER, x.name) for x in self.servers], selected)
		self.selectionChanged()

	def selectionChanged(self):
		if not self.isClosed:
			server = self["devicelist"].current()
			self.showDetails("\n".join([server.name, server.model, server.address]) if server else "", server.icon if server else "")

	def openServer(self):
		server = self["devicelist"].current()
		if server:
			self.session.open(DLNAFileBrowser, server, self.servers)

	def setupClosed(self, *args):
		if self.usedServers != config.plugins.dlnabrowser.servers.value:
			self.usedServers = config.plugins.dlnabrowser.servers.value
			self.search()


class Folder:
	"""A shown folder or the result of a search."""

	def __init__(self, title, load):
		self.title = title
		self.load = load  # load(start): entries, next start
		self.entries = []
		self.selected = None
		self.following = 0  # start of the next page, 0: nothing is loaded yet
		self.complete = False


class DLNAFileBrowser(DLNAScreen):
	MEGABYTE, GIGABYTE = 1000000, 1000000000
	MAX_ENTRIES = 20000
	MAX_PLAYLIST = 1000
	MAX_REQUESTS = 200

	skin = """
	<screen name="DLNAFileBrowser" position="center,center" size="1160,620" resolution="1280,720" title="File Browser">
		<widget name="directory" position="20,10" size="960,30" font="Regular;20" valign="center" noWrap="1" />
		<widget name="position" position="990,10" size="150,30" font="Regular;20" halign="right" valign="center" />
		<widget name="filelist" position="20,50" size="760,476" scrollbarMode="showOnDemand" />
		<widget name="cover" position="800,50" size="340,220" alphatest="blend" />
		<widget name="details" position="800,284" size="340,242" font="Regular;18" />
		<widget source="key_menu" render="Label" position="940,534" size="90,28" font="Regular;18" halign="right" valign="center" />
		<widget source="key_info" render="Label" position="1050,534" size="90,28" font="Regular;18" halign="right" valign="center" />
		<widget name="status" position="20,534" size="900,28" font="Regular;18" valign="center" />
		<eLabel position="20,608" size="270,4" backgroundColor="#c00000" />
		<eLabel position="303,608" size="270,4" backgroundColor="#00a000" />
		<eLabel position="586,608" size="270,4" backgroundColor="#c0a000" />
		<eLabel position="870,608" size="270,4" backgroundColor="#0050d0" />
		<widget source="key_red" render="Label" position="20,573" size="270,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="303,573" size="270,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="586,573" size="270,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_blue" render="Label" position="870,573" size="270,32" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, server, servers):
		DLNAScreen.__init__(self, session)
		self.setTitle(server.name)
		self.server = server
		self.servers = servers
		self.folders = [Folder(server.name, lambda start: server.browse("0", start))]
		self.collecting = False
		self["filelist"] = EntryList()
		self["filelist"].onSelectionChanged.append(self.selectionChanged)
		for name in ("directory", "position", "status"):
			self[name] = Label()
		self["key_red"] = StaticText(_("Close"))
		self["key_green"] = StaticText(_("Play all"))
		self["key_yellow"] = StaticText(_("Sort"))
		self["key_blue"] = StaticText(_("Search"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions"], {
			"ok": (self.openEntry, _("Open the folder or play the file")),
			"cancel": (self.back, _("Back to the previous folder")),
			"red": (self.close, _("Back to the servers")),
			"green": (self.playAll, _("Play all files of the folder")),
			"yellow": (self.changeSort, _("Change the order")),
			"blue": (self.askSearch, _("Search for a title on the server"))
		}, prio=-1)
		self.onLayoutFinish.append(self.showFolder)

	# Folders

	def showFolder(self):
		folder = self.folders[-1]
		self["directory"].setText(" / ".join([x.title for x in self.folders]))
		self["status"].setText("")
		self.showEntries()
		if not folder.complete:
			self.loadPage(folder)

	def loadPage(self, folder):
		self["status"].setText(_("Loading..."))
		deferToThread(folder.load, folder.following).addCallbacks(self.pageLoaded, self.pageFailed, callbackArgs=(folder,), errbackArgs=(folder,)).addErrback(self.logFailure)

	def pageLoaded(self, result, folder):
		if self.isClosed or folder is not self.folders[-1]:  # Left in the meantime, it continues when it is shown again.
			return
		entries, following = result
		folder.entries += entries
		folder.complete = following <= folder.following or len(folder.entries) >= self.MAX_ENTRIES
		folder.following = following
		if folder.complete or len(folder.entries) >= 2 * len(self["filelist"].entries):  # Not after each page, that takes too long in huge folders.
			self.showEntries()
		if not folder.complete:
			self.loadPage(folder)
		elif folder.entries:
			self["status"].setText("")
		else:
			self["status"].setText(_("Nothing found."))

	def pageFailed(self, failure, folder):
		if not failure.check(UpnpError):
			self.logFailure(failure)
		if not self.isClosed and folder is self.folders[-1]:
			if len(folder.entries) > len(self["filelist"].entries):
				self.showEntries()
			self["status"].setText(_("The folder cannot be loaded: %s") % failure.getErrorMessage())

	def showEntries(self):
		folder = self.folders[-1]
		selected = folder.selected  # The list changes the selection while it is filled.
		sort = config.plugins.dlnabrowser.sort.value
		if sort == "server":
			entries = folder.entries
		else:
			entries = sorted(folder.entries, key=lambda x: x.title.lower())
			if sort == "date":
				entries.sort(key=lambda x: x.date, reverse=True)
			entries.sort(key=lambda x: x.kind != FOLDER)
		self["filelist"].setEntries([(x, x.kind, x.title) for x in entries], selected)
		self.selectionChanged()

	def selectionChanged(self):
		if self.isClosed:
			return
		entry = self["filelist"].current()
		self.folders[-1].selected = entry
		count = len(self["filelist"].entries)
		self["position"].setText(f"{self['filelist'].getSelectedIndex() + 1} / {count}" if count else "")
		self.showDetails(self.describe(entry) if entry else "", entry.cover if entry else "")

	def describe(self, entry):
		lines = [entry.title, entry.artist, entry.album, entry.genre, entry.date]
		if entry.kind == FOLDER and entry.children >= 0:
			lines.append(ngettext("%d entry", "%d entries", entry.children) % entry.children)
		if entry.duration:
			lines.append(service.time(entry.duration))
		if entry.resolution:
			lines.append(entry.resolution)
		if entry.size:
			lines.append(f"{entry.size / self.GIGABYTE:.2f} GB" if entry.size >= self.GIGABYTE else f"{entry.size / self.MEGABYTE:.1f} MB")
		lines.append(entry.text)
		return "\n".join([x for x in lines if x])

	def back(self):
		if len(self.folders) > 1:
			self.folders.pop()
			self.showFolder()
		else:
			self.close()

	def openFolder(self, title, load):
		self.folders.append(Folder(title, load))
		self.showFolder()

	def changeSort(self):
		config.plugins.dlnabrowser.sort.selectNext()
		config.plugins.dlnabrowser.sort.save()
		self.showEntries()
		self["status"].setText(f"{_('Sort by')}: {config.plugins.dlnabrowser.sort.getText()}")

	def setupClosed(self, *args):
		self.showEntries()

	# Search

	def askSearch(self):
		deferToThread(self.server.canSearch).addCallback(self.searchChecked).addErrback(self.logFailure)

	def searchChecked(self, possible):
		if self.isClosed or not self.execing:
			return
		if possible:
			self.session.openWithCallback(self.search, VirtualKeyBoard, title=_("Search for a title on the server"), text="")
		else:
			self.showMessage(_("This server cannot search."))

	def search(self, text):
		if text and text.strip():
			text = text.strip()
			server = self.server  # The screen can be closed while the thread runs.
			self.openFolder(f"{_('Search')}: {text}", lambda start: server.search(text, start))

	# Playback

	def openEntry(self):
		entry = self["filelist"].current()
		if not entry:
			return
		if entry.kind == FOLDER:
			server = self.server  # The screen can be closed while the thread runs.
			self.openFolder(entry.title, lambda start: server.browse(entry.entryId, start))
		elif not entry.url or entry.kind not in (MOVIE, MUSIC, PICTURE):
			self.showMessage(_("This file cannot be played."))
		else:
			entries = [x for x in self["filelist"].entries if x.kind == entry.kind and x.url]
			self.play(entries, entries.index(entry))

	def play(self, entries, index=0, playAll=False):
		kind = entries[index].kind
		if kind == PICTURE:
			self.session.openWithCallback(self.played, DLNAImageViewer, entries, index, playAll)
		elif kind == MUSIC:
			self.session.openWithCallback(self.played, DLNAMusicPlayer, entries, index)
		else:
			self.session.openWithCallback(self.played, DLNAMoviePlayer, entries, index, playAll)

	def played(self, *args):
		"""Selects the last played file."""
		entry = args[0] if args else None
		if entry in self["filelist"].entries:
			self["filelist"].moveToIndex(self["filelist"].entries.index(entry))

	def playAll(self):
		entry = self["filelist"].current()
		if not entry or self.collecting:
			return
		if entry.kind == FOLDER:
			self.collecting = True
			self["status"].setText(_("Collecting the files..."))
			deferToThread(self.server.collect, entry.entryId, self.MAX_PLAYLIST, self.MAX_REQUESTS).addBoth(self.collected)
		else:
			entries = [x for x in self["filelist"].entries if x.kind == entry.kind and x.url]
			if entry in entries:
				self.play(entries, entries.index(entry), True)

	def collected(self, result):
		if self.isClosed:
			return
		self.collecting = False
		if not isinstance(result, list):
			self["status"].setText(_("The folder cannot be loaded: %s") % result.getErrorMessage())
		elif not self.execing:  # Something else was opened in the meantime.
			self["status"].setText("")
		elif result:
			self["status"].setText("")
			self.play(result, 0, True)
		else:
			self["status"].setText(_("Nothing found."))


class DLNABrowserSetup(Setup):
	def __init__(self, session):
		# The language domain without a keyword: updatepot.sh searches the sources for its assignment.
		Setup.__init__(self, session, "DLNABrowser", "Extensions/DLNABrowser", PluginLanguageDomain)


class DLNABrowserAbout(Screen, HelpableScreen):
	skin = """
	<screen name="DLNABrowserAbout" position="center,center" size="900,500" resolution="1280,720" title="About the DLNA Browser">
		<widget name="names" position="20,10" size="220,250" font="Regular;20" />
		<widget name="values" position="250,10" size="630,250" font="Regular;20" />
		<widget name="servers" position="20,265" size="860,180" font="Regular;18" />
		<eLabel position="20,488" size="230,4" backgroundColor="#c00000" />
		<widget source="key_red" render="Label" position="20,453" size="230,32" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, servers):
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.setTitle(_("About the DLNA Browser"))
		lines = [
			(_("Version"), __version__),
			(_("License"), "GNU GPL"),
			(_("Authors"), "Vu+, OE-Alliance"),
			(_("Contributors"), "jbleyel, Masta2002"),
			(_("Translators"), "mosad (ar), Manfred Aabye (de), mapi68 (it), Vytenis P. (lt),"),
			("", "Rob van der Does (nl), nunigaia (pt), litvcom (ru, uk)"),
			(_("Source code"), "github.com/oe-alliance-plugins/DLNABrowser"),
			("", ""),
			(_("Player"), config.plugins.dlnabrowser.player.getText())
		]
		self["names"] = Label("\n".join([x[0] for x in lines]))
		self["values"] = Label("\n".join([x[1] for x in lines]))
		found = [f"{x.name}  -  {x.address}  -  {x.model}" for x in servers]
		self["servers"] = Label("\n".join([f"{_('Media servers')}: {len(servers)}", *found]))
		self["key_red"] = StaticText(_("Close"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions"], {
			"ok": (self.close, _("Close")),
			"cancel": (self.close, _("Close")),
			"red": (self.close, _("Close"))
		}, prio=-1)
