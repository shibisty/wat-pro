"""
Screenshot and video recording of the browser window.

Screenshot: a plain QWidget.grab() of the browser viewport (the currently
visible, rendered content at the current device size) — not a
full-scrollable-page capture. Saved as PNG to the OS Pictures folder.

Video recording: uses Qt Multimedia's window capture
(QWindowCapture/QMediaCaptureSession/QMediaRecorder) rather than any
custom frame-by-frame encoding.

IMPORTANT LIMITATION, worth knowing upfront: QWindowCapture only captures
whole top-level OS windows via QCapturableWindow, matched here by window
title — there's no public API to hand it an arbitrary child QWidget like
web_view directly (a plain QWidget that isn't itself a top-level window
has no meaningful windowHandle() for this purpose). So this records the
ENTIRE application window (the browser fills most of it, but the side
panels/menu bar are included too), not a tight crop of just the browser
area. A pixel-exact browser-only crop would need a different, much more
involved approach (e.g. per-frame grabbing + custom encoding), which
isn't what's implemented here.

Audio is optional and, when enabled, is microphone input (QAudioInput) —
not the page's own audio output. Capturing what a page is actually
playing (loopback/system audio) needs OS-specific handling this doesn't
attempt.

NOTE on the custom Qt build: this project runs against a custom-compiled
PyQt6/Qt6 with a proprietary-codec (H.264/AAC) QtWebEngine (see
build264.bat / wat_pro_h264.spec). As of the current build dropped into
C:\\qt6install, that build does NOT include the Multimedia module at all
(no Qt6Multimedia.dll, no multimedia plugins, no Multimedia.json module
descriptor) — so QMediaRecorder genuinely cannot work until a build that
includes Multimedia is compiled and swapped in. This is intentional here:
rather than working around that with a non-Qt frame-capture fallback, the
video-recording button simply stays disabled (see MULTIMEDIA_AVAILABLE /
scenario_editor_page.py) until such a build is in place.
"""

import os

from PyQt6.QtCore import QStandardPaths, QDateTime, QUrl

# QtMultimedia is a genuinely optional dependency here: this project has a
# history of running against a custom-compiled PyQt6/Qt6 (see the H.264/
# WebEngine codec work elsewhere in the project) where modules that
# weren't part of that custom build simply aren't importable — a
# ModuleNotFoundError here must not take down the whole app, since
# take_screenshot() below has nothing to do with QtMultimedia at all and
# should keep working regardless. video recording specifically gets
# disabled (see scenario_editor_page.py, which checks
# MULTIMEDIA_AVAILABLE before enabling the button) rather than the import
# itself crashing the app on startup.
try:
    from PyQt6.QtMultimedia import (
        QWindowCapture, QMediaCaptureSession, QMediaRecorder, QAudioInput,
    )
    MULTIMEDIA_AVAILABLE = True
except ImportError:
    MULTIMEDIA_AVAILABLE = False


class CaptureMixin:
    def take_screenshot(self):
        pictures_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        if not pictures_dir:
            self.log(self.t("log_screenshot_no_pictures_dir"), "error")
            return
        save_dir = os.path.join(pictures_dir, "WAT Pro")
        try:
            os.makedirs(save_dir, exist_ok=True)
        except OSError as e:
            self.log(self.t("log_screenshot_failed").format(error=str(e)), "error")
            return

        timestamp = QDateTime.currentDateTime().toString("yyyy-MM-dd_HH-mm-ss")
        path = os.path.join(save_dir, f"screenshot_{timestamp}.png")

        pixmap = self.web_view.grab()
        if pixmap.isNull() or not pixmap.save(path, "PNG"):
            self.log(self.t("log_screenshot_failed").format(error=path), "error")
            return
        self.log(self.t("log_screenshot_saved").format(path=path), "ok")

    # ---------------- Video recording ----------------

    def toggle_video_recording(self):
        if not MULTIMEDIA_AVAILABLE:
            self.log(self.t("log_multimedia_unavailable"), "error")
            return
        recorder = getattr(self, "_media_recorder", None)
        if recorder is not None and recorder.recorderState() == QMediaRecorder.RecorderState.RecordingState:
            self._stop_video_recording()
        else:
            self._start_video_recording()

    def _find_own_capturable_window(self):
        """
        QWindowCapture only takes a QCapturableWindow — an opaque handle
        into the OS's own list of top-level windows — not a QWindow/
        QWidget reference directly. We match it back to our own window by
        title, which is the only public hook available for this.
        """
        target_title = self.window().windowTitle()
        for cw in QWindowCapture.capturableWindows():
            if cw.description() == target_title:
                return cw
        return None

    def _start_video_recording(self):
        match = self._find_own_capturable_window()
        if match is None:
            self.log(self.t("log_recording_window_not_found"), "error")
            return

        videos_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        if not videos_dir:
            self.log(self.t("log_recording_no_videos_dir"), "error")
            return
        save_dir = os.path.join(videos_dir, "WAT Pro")
        try:
            os.makedirs(save_dir, exist_ok=True)
        except OSError as e:
            self.log(self.t("log_recording_start_failed").format(error=str(e)), "error")
            return

        timestamp = QDateTime.currentDateTime().toString("yyyy-MM-dd_HH-mm-ss")
        path = os.path.join(save_dir, f"recording_{timestamp}.mp4")

        # Keep references on self — Qt objects with no Python owner get
        # garbage-collected even while the underlying capture/recording
        # is still supposed to be running, silently killing the recording.
        self._window_capture = QWindowCapture()
        self._window_capture.setWindow(match)

        self._capture_session = QMediaCaptureSession()
        self._capture_session.setWindowCapture(self._window_capture)

        self._audio_input = None
        if getattr(self, "record_audio_checkbox", None) is not None and self.record_audio_checkbox.isChecked():
            self._audio_input = QAudioInput()
            self._capture_session.setAudioInput(self._audio_input)

        self._media_recorder = QMediaRecorder()
        self._media_recorder.errorOccurred.connect(self._on_recorder_error)
        self._media_recorder.setOutputLocation(QUrl.fromLocalFile(path))
        self._capture_session.setRecorder(self._media_recorder)

        self._window_capture.setActive(True)
        self._media_recorder.record()

        self.record_video_btn.setText("⏹")
        self.record_video_btn.setProperty("recording", "true")
        self.record_video_btn.style().unpolish(self.record_video_btn)
        self.record_video_btn.style().polish(self.record_video_btn)
        self.log(self.t("log_video_recording_started").format(path=path), "info")

    def _stop_video_recording(self):
        recorder = getattr(self, "_media_recorder", None)
        if recorder is not None:
            recorder.stop()
        capture = getattr(self, "_window_capture", None)
        if capture is not None:
            capture.setActive(False)

        self.record_video_btn.setText("🎥")
        self.record_video_btn.setProperty("recording", "false")
        self.record_video_btn.style().unpolish(self.record_video_btn)
        self.record_video_btn.style().polish(self.record_video_btn)

        saved_path = recorder.actualLocation().toLocalFile() if recorder is not None else ""
        if saved_path:
            self.log(self.t("log_video_recording_saved").format(path=saved_path), "ok")
        else:
            self.log(self.t("log_video_recording_stopped"), "ok")

    def _on_recorder_error(self, error, error_string):
        self.log(self.t("log_recording_start_failed").format(error=error_string), "error")
        self._stop_video_recording()
