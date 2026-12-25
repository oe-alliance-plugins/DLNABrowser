# Playback of movies, music and pictures. Loaded with ui.py when the plugin is opened.
from inspect import signature
from os import close, remove, write
from tempfile import mkstemp

from enigma import ePicLoad, eServiceReference, eTimer, gPixmapPtr, iPlayableService
from twisted.internet.threads import deferToThread

from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.ServiceEventTracker import ServiceEventTracker
from Components.Sources.StaticText import StaticText
from Components.SystemInfo import BoxInfo
from Screens.HelpMenu import HelpableScreen
from Screens.InfoBar import MoviePlayer
from Screens.Screen import Screen

from . import _
from .upnp import http


class PictureLoader:
	"""Loads a picture of a server in the background and shows it in a pixmap of a screen."""

	MAX_SIZE = 64 * 1024 * 1024
	IS_SKIN_COLOR = BoxInfo.getItem("distro") == "openatv"  # There alpha FF is transparent like in a skin, in other images it is opaque.

	def __init__(self, screen, name, transparent=True, callback=None):
		self.screen = screen
		self.name = name
		self.background = "#FF000000" if transparent == self.IS_SKIN_COLOR else "#00000000"  # The borders beside the picture.
		self.callback = callback  # callback(shown)
		self.url = ""  # the wanted picture
		self.decoding = False
		self.decodingUrl = ""
		self.waiting = None
		self.loader = None
		self.path = ""
		self.closed = False
		screen.onClose.append(self.close)

	def show(self, url, again=False):
		if url != self.url or again:
			self.url = url
			if url:
				deferToThread(http.fetch, url, limit=self.MAX_SIZE).addCallbacks(self.fetched, self.failed, callbackArgs=(url,), errbackArgs=(url,))
			else:
				self.clear()

	def failed(self, failure, url):
		print(f"[DLNABrowser] picture: {failure.getErrorMessage()}")
		self.finished(url, False)

	def fetched(self, data, url):
		if self.closed or url != self.url:
			return
		if self.decoding:  # The decoder only does one at a time.
			self.waiting = (data, url)
			return
		pixmap = self.screen[self.name].instance
		size = pixmap and pixmap.size()
		if not size or not size.width() or not size.height():  # A skin without this widget.
			return
		self.removeFile()
		handle, self.path = mkstemp(prefix="dlnabrowser_")
		try:
			write(handle, data)
		except OSError as error:  # /tmp is full
			print(f"[DLNABrowser] picture: {error}")
		finally:
			close(handle)
		if self.loader is None:
			self.loader = ePicLoad()
			self.loader.PictureData.get().append(self.decoded)
		self.loader.setPara((size.width(), size.height(), 1, 1, False, 1, self.background))
		self.waiting = None
		self.decodingUrl = url
		self.decoding = self.loader.startDecode(self.path) == 0
		if not self.decoding:
			self.finished(url, False)

	def decoded(self, info=None):  # The info of the picture is not needed.
		self.decoding = False
		if self.closed:
			return
		if self.waiting:  # Another picture was selected in the meantime.
			self.fetched(*self.waiting)
		elif self.decodingUrl == self.url:
			picture = self.loader.getData()
			if picture is not None:
				self.screen[self.name].instance.setPixmap(picture)
				self.screen[self.name].show()
			self.finished(self.url, picture is not None)

	def finished(self, url, shown):
		if not self.closed and url == self.url:
			if not shown:
				self.clear()
			if self.callback:
				self.callback(shown)

	def clear(self):
		pixmap = self.screen[self.name].instance
		if pixmap:
			pixmap.setPixmap(gPixmapPtr())

	def removeFile(self):
		if self.path:
			try:
				remove(self.path)
			except OSError:
				pass
			self.path = ""

	def close(self):
		self.closed = True
		if self.loader is not None:
			self.loader.PictureData.get().remove(self.decoded)
			self.loader = None
		self.removeFile()


class Service:
	"""The service of an entry for enigma2."""

	def reference(self, entry):
		reference = eServiceReference(int(config.plugins.dlnabrowser.player.value), 0, entry.url)
		reference.setName(entry.title)
		return reference

	def time(self, seconds):
		minutes, seconds = divmod(seconds, 60)
		return f"{minutes // 60}:{minutes % 60:02d}:{seconds:02d}"


class DLNAMoviePlayer(MoviePlayer):
	ENABLE_RESUME_SUPPORT = False  # It asks before a stream can be searched.

	def __init__(self, session, entries, index=0, playAll=False):
		self.entries = entries
		self.index = index
		self.playAll = playAll or config.plugins.dlnabrowser.autoplay.value
		reference = service.reference(entries[index])
		if "fromMovieSelection" in signature(MoviePlayer.__init__).parameters:
			MoviePlayer.__init__(self, session, reference, fromMovieSelection=False)  # Keeps the "last movie played" of openATV.
		else:
			MoviePlayer.__init__(self, session, reference)
		self.skinName = "MoviePlayer"
		self["dlnaActions"] = HelpableActionMap(self, ["MediaPlayerActions"], {
			"previous": (self.previousEntry, _("Previous")),
			"next": (self.nextEntry, _("Next"))
		}, prio=-1)

	def playEntry(self, index):
		self.index = index
		self.cur_service = service.reference(self.entries[index])
		self.session.nav.playService(self.cur_service)

	def previousEntry(self):
		if self.index > 0:
			self.playEntry(self.index - 1)

	def nextEntry(self):
		if self.index < len(self.entries) - 1:
			self.playEntry(self.index + 1)

	def showMovies(self, *args):
		"""No movie list here."""

	up = down = showMovies  # These keys open the movie list too.

	def leavePlayer(self):
		self.close(self.entries[self.index])

	def leavePlayerOnExit(self):
		self.leavePlayer()

	def doEofInternal(self, playing):
		if playing and self.execing:
			if self.playAll and self.index < len(self.entries) - 1:
				self.nextEntry()
			else:
				self.leavePlayer()


class DLNAMusicPlayer(Screen, HelpableScreen):
	SEEK = 30  # seconds

	skin = """
	<screen name="DLNAMusicPlayer" position="center,center" size="900,400" resolution="1280,720" title="DLNA Music Player">
		<widget name="cover" position="20,20" size="280,280" alphatest="blend" />
		<widget name="title" position="320,20" size="560,64" font="Regular;26" />
		<widget name="artist" position="320,92" size="560,30" font="Regular;22" />
		<widget name="album" position="320,126" size="560,30" font="Regular;22" />
		<widget name="next" position="320,176" size="560,56" font="Regular;18" foregroundColor="#a0a0a0" />
		<widget source="session.CurrentService" render="Progress" position="320,250" size="560,10" borderWidth="1">
			<convert type="ServicePosition">Position</convert>
		</widget>
		<widget source="session.CurrentService" render="Label" position="320,270" size="150,28" font="Regular;20">
			<convert type="ServicePosition">Position</convert>
		</widget>
		<widget name="position" position="500,270" size="200,28" font="Regular;20" halign="center" />
		<widget source="session.CurrentService" render="Label" position="730,270" size="150,28" font="Regular;20" halign="right">
			<convert type="ServicePosition">Length</convert>
		</widget>
		<eLabel position="20,388" size="205,4" backgroundColor="#c00000" />
		<eLabel position="238,388" size="205,4" backgroundColor="#00a000" />
		<eLabel position="456,388" size="205,4" backgroundColor="#c0a000" />
		<eLabel position="675,388" size="205,4" backgroundColor="#0050d0" />
		<widget source="key_red" render="Label" position="20,353" size="205,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_green" render="Label" position="238,353" size="205,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_yellow" render="Label" position="456,353" size="205,32" font="Regular;20" halign="center" valign="center" />
		<widget source="key_blue" render="Label" position="675,353" size="205,32" font="Regular;20" halign="center" valign="center" />
	</screen>"""

	def __init__(self, session, entries, index=0):
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.setTitle(_("DLNA Music Player"))
		self.entries = entries
		self.index = index
		self.paused = False
		self.lastService = session.nav.getCurrentlyPlayingServiceReference()
		for name in ("title", "artist", "album", "next", "position"):
			self[name] = Label()
		self["cover"] = Pixmap()
		self["key_red"] = StaticText(_("Close"))
		self["key_green"] = StaticText(_("Pause"))
		self["key_yellow"] = StaticText(_("Previous"))
		self["key_blue"] = StaticText(_("Next"))
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "DirectionActions", "MediaPlayerActions"], {
			"ok": (self.playPause, _("Pause or continue")),
			"cancel": (self.stop, _("Close")),
			"red": (self.stop, _("Close")),
			"stop": (self.stop, _("Close")),
			"green": (self.playPause, _("Pause or continue")),
			"yellow": (self.previousEntry, _("Previous")),
			"blue": (self.nextEntry, _("Next")),
			"up": (self.previousEntry, _("Previous")),
			"down": (self.nextEntry, _("Next")),
			"previous": (self.previousEntry, _("Previous")),
			"next": (self.nextEntry, _("Next")),
			"left": (self.seekBack, _("Skip back")),
			"right": (self.seekForward, _("Skip forward"))
		}, prio=-1)
		self["pauseActions"] = HelpableActionMap(self, ["InfobarSeekActions"], {
			"playpauseService": (self.playPause, _("Pause or continue")),
			"pauseService": (self.playPause, _("Pause or continue"))
		}, prio=-2)
		self.cover = PictureLoader(self, "cover")
		self.tracker = ServiceEventTracker(screen=self, eventmap={iPlayableService.evEOF: self.endOfFile})
		self.onLayoutFinish.append(self.play)

	def play(self):
		entry = self.entries[self.index]
		self.paused = False
		self["key_green"].setText(_("Pause"))
		self["title"].setText(entry.title)
		self["artist"].setText(entry.artist)
		self["album"].setText(entry.album)
		self["next"].setText(f"{_('Next')}: {self.entries[self.index + 1].title}" if self.index < len(self.entries) - 1 else "")
		self["position"].setText(f"{self.index + 1} / {len(self.entries)}")
		self.cover.show(entry.cover)
		self.session.nav.playService(service.reference(entry))

	def previousEntry(self):
		if self.index > 0:
			self.index -= 1
			self.play()

	def nextEntry(self):
		if self.index < len(self.entries) - 1:
			self.index += 1
			self.play()

	def endOfFile(self):
		if self.index < len(self.entries) - 1:
			self.nextEntry()
		else:
			self.stop()

	def playPause(self):
		current = self.session.nav.getCurrentService()
		pause = current and current.pause()
		if pause:
			if self.paused:
				pause.unpause()
			else:
				pause.pause()
			self.paused = not self.paused
			self["key_green"].setText(_("Continue") if self.paused else _("Pause"))

	def seek(self, direction):
		current = self.session.nav.getCurrentService()
		seek = current and current.seek()
		if seek and seek.isCurrentlySeekable():
			step = self.SEEK * 90000
			(positionError, position), (lengthError, length) = seek.getPlayPosition(), seek.getLength()
			if direction > 0 and not positionError and not lengthError and 0 < length <= position + step:
				self.nextEntry()  # Not behind the end.
			else:
				seek.seekRelative(direction, step)

	def seekBack(self):
		self.seek(-1)

	def seekForward(self):
		self.seek(1)

	def stop(self):
		if self.lastService:
			self.session.nav.playService(self.lastService)
		else:
			self.session.nav.stopService()
		self.close(self.entries[self.index])


class DLNAImageViewer(Screen, HelpableScreen):
	skin = """
	<screen name="DLNAImageViewer" position="0,0" size="1280,720" resolution="1280,720" flags="wfNoBorder" backgroundColor="#00000000">
		<widget name="image" position="0,0" size="1280,720" zPosition="1" />
		<widget source="message" render="Label" position="30,20" size="1220,30" font="Regular;22" noWrap="1" foregroundColor="#0038ff48" borderColor="#00000000" borderWidth="2" transparent="1" zPosition="2" />
	</screen>"""

	def __init__(self, session, entries, index=0, slideshow=False):
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.entries = entries
		self.index = index
		self.slideshow = slideshow
		self.showText = True
		self.text = ""
		self["image"] = Pixmap()
		self["message"] = StaticText()
		self["actions"] = HelpableActionMap(self, ["OkCancelActions", "ColorActions", "DirectionActions", "InfoActions", "MediaPlayerActions"], {
			"cancel": (self.leave, _("Close")),
			"red": (self.leave, _("Close")),
			"stop": (self.leave, _("Close")),
			"ok": (self.toggleSlideshow, _("Start or stop the slideshow")),
			"green": (self.toggleSlideshow, _("Start or stop the slideshow")),
			"blue": (self.toggleSlideshow, _("Start or stop the slideshow")),
			"left": (self.previousPicture, _("Previous")),
			"up": (self.previousPicture, _("Previous")),
			"right": (self.nextPicture, _("Next")),
			"down": (self.nextPicture, _("Next")),
			"info": (self.toggleText, _("Show or hide the title")),
			"yellow": (self.toggleText, _("Show or hide the title"))
		}, prio=-1)
		self.picture = PictureLoader(self, "image", False, self.pictureShown)
		self.timer = eTimer()
		self.timer.callback.append(self.slide)
		self.onClose.append(self.timer.stop)
		self.onLayoutFinish.append(self.load)

	def load(self):
		self.timer.stop()
		self.setText(_("Please wait, Loading image."))
		self.picture.show(self.entries[self.index].url, True)

	def setText(self, text):
		slideshow = f"  [{_('Slideshow')}]" if self.slideshow else ""
		self["message"].setText(f"{text}{slideshow}" if self.showText else "")

	def pictureShown(self, shown):
		entry = self.entries[self.index]
		parts = [f"({self.index + 1}/{len(self.entries)}) {entry.title}", entry.resolution, entry.date]
		self.text = "  ".join([x for x in parts if x])
		if not shown:
			self.text = f"{self.text}  {_('This picture cannot be shown.')}"
		self.setText(self.text)
		if self.slideshow:
			self.timer.start(int(config.plugins.dlnabrowser.slideshow.value) * 1000, True)

	def previousPicture(self):
		self.index = (self.index - 1) % len(self.entries)
		self.load()

	def nextPicture(self):
		self.index = (self.index + 1) % len(self.entries)
		self.load()

	def slide(self):
		if self.index == len(self.entries) - 1 and not config.plugins.dlnabrowser.repeat.value:
			self.slideshow = False
			self.setText(self.text)
		else:
			self.nextPicture()

	def toggleSlideshow(self):
		self.slideshow = not self.slideshow
		self.timer.stop()
		self.setText(self.text)
		if self.slideshow:
			self.nextPicture()

	def toggleText(self):
		self.showText = not self.showText
		self.setText(self.text)

	def leave(self):
		self.close(self.entries[self.index])


service = Service()
