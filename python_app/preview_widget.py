"""Video preview: mpv decodes, and a shader flattens one eye of the VR image."""

import math
import os
from pathlib import Path

from projection import detect_lens
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QOpenGLContext
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

# python-mpv looks for libmpv-2.dll on PATH.
os.environ["PATH"] = str(Path(__file__).parent) + os.pathsep + os.environ["PATH"]
import mpv

GL_TRIANGLES = 0x0004
GL_CULL_FACE = 0x0B44
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_SCISSOR_TEST = 0x0C11
GL_TEXTURE_2D = 0x0DE1
GL_LINEAR = 0x2601
GL_LINEAR_MIPMAP_LINEAR = 0x2703
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_MIN_FILTER = 0x2801
GL_COLOR_BUFFER_BIT = 0x4000
GL_RGBA8 = 0x8058
GL_CLAMP_TO_EDGE = 0x812F
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_TEXTURE0 = 0x84C0
GL_FRAMEBUFFER = 0x8D40

MAX_TEXTURE_WIDTH = 8192
DEFAULT_FOV, MIN_FOV, MAX_FOV = 90.0, 25.0, 130.0

VERTEX_SHADER = """#version 330 core
out vec2 screen;
void main() {
    screen = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
    gl_Position = vec4(screen, 0.0, 1.0);
}
"""

# Texture rows run from the top of the picture to the bottom.
FRAGMENT_SHADER = """#version 330 core
const float PI = 3.14159265358979;
in vec2 screen;
out vec4 color;
uniform sampler2D video;
uniform int flatten_view;
uniform float eye;         // 0 = left, 1 = right
uniform float lens;        // fisheye angle in radians, 0 = equirectangular
uniform float yaw;
uniform float pitch;
uniform float view_scale;  // tan(half the vertical field of view)
uniform float aspect;      // width / height of the widget
uniform float video_aspect;

void main() {
    color = vec4(0.0, 0.0, 0.0, 1.0);
    if (flatten_view == 0) {
        vec2 p = screen * vec2(max(aspect / video_aspect, 1.0),
                               max(video_aspect / aspect, 1.0));
        if (max(abs(p.x), abs(p.y)) <= 1.0)
            color.rgb = textureLod(video, vec2(0.5 + 0.5 * p.x, 0.5 - 0.5 * p.y),
                                   max(0.0, log2(textureSize(video, 0).x
                                                 * dFdx(p.x) * 0.5))).rgb;
        return;
    }
    vec3 d = normalize(vec3(screen.x * view_scale * aspect, screen.y * view_scale, 1.0));
    d = vec3(d.x, d.y * cos(pitch) + d.z * sin(pitch), d.z * cos(pitch) - d.y * sin(pitch));
    d = vec3(d.x * cos(yaw) + d.z * sin(yaw), d.y, d.z * cos(yaw) - d.x * sin(yaw));

    vec2 p;  // -1..1 across one eye
    if (lens > 0.0) {
        float r = acos(clamp(d.z, -1.0, 1.0)) / (lens * 0.5);
        if (r > 1.0) return;
        p = r * d.xy / max(length(d.xy), 1e-6);
    } else {
        p = vec2(atan(d.x, d.z), asin(clamp(d.y, -1.0, 1.0))) / (PI * 0.5);
        if (abs(p.x) > 1.0) return;
    }
    vec2 uv = vec2(0.5 + 0.5 * p.x, 0.5 - 0.5 * p.y);
    color.rgb = textureLod(video, vec2((uv.x + eye) * 0.5, uv.y), 0.0).rgb;
}
"""


class PreviewWidget(QOpenGLWidget):
    """Plays a video and shows a flattened, movable view of one eye."""

    position_changed = Signal(float)
    duration_changed = Signal(float)
    playing_changed = Signal(bool)
    load_failed = Signal(str)
    clicked = Signal()
    _frame_ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.position = 0.0
        self.duration = 0.0
        self.is_playing = False
        self.at_end = False
        self.lens = None
        self.flattened = True
        self.right_eye = False
        self.reset_view()

        # Placeholder until the size is known: mpv waits for every frame to be drawn.
        self._size = (64, 32)
        self._last_mouse = None
        self._render_context = None
        self._framebuffer = None
        self._program = None
        self._vertex_array = None
        self._frame_ready.connect(self._on_frame_ready, Qt.QueuedConnection)
        self.frameSwapped.connect(self._on_frame_swapped)
        self.setMinimumHeight(200)

        self.player = mpv.MPV(
            vo="libmpv",
            hwdec="nvdec,auto-copy",
            keep_open="yes",
            pause=True,
            osd_level=0,
            log_handler=lambda level, prefix, text: print(
                f"mpv {level} {prefix}: {text.strip()}"
            ),
            loglevel="error",
        )
        # These callbacks run on mpv's thread, so they only store values and emit.
        self.player.observe_property("time-pos", self._on_time)
        self.player.observe_property("duration", self._on_duration)
        self.player.observe_property("pause", self._on_pause)
        self.player.observe_property("eof-reached", self._on_eof)
        self.player.observe_property("video-params", self._on_video_params)
        self.player.event_callback("end-file")(self._on_end_file)

    def _on_time(self, _name, value):
        if value is not None:
            self.position = max(0.0, value)
            self.position_changed.emit(self.position)

    def _on_duration(self, _name, value):
        if value:
            self.duration = value
            self.duration_changed.emit(value)

    def _on_pause(self, _name, value):
        self.is_playing = not value
        self.playing_changed.emit(self.is_playing)

    def _on_eof(self, _name, value):
        self.at_end = bool(value)

    def _on_video_params(self, _name, value):
        if value:
            self._size = (value["w"], value["h"])
            self._frame_ready.emit()

    def _on_end_file(self, event):
        if event.data.reason == mpv.MpvEventEndFile.ERROR:
            self.load_failed.emit("The video could not be played")

    # Playback

    def load(self, path):
        self.position = self.duration = 0.0
        self.at_end = False
        self.lens = detect_lens(path)
        self.flattened = self.lens is not None
        self.reset_view()
        self.pause()
        self.player.command_async("loadfile", str(path))

    def play(self):
        if self.duration:
            if self.at_end:
                self.seek(0)
            self.player.command_async("set", "pause", "no")

    def pause(self):
        self.player.command_async("set", "pause", "yes")

    def seek(self, seconds, exact=True):
        """Seek to a time. Inexact seeks go to a keyframe, which is faster."""
        if self.duration:
            seconds = max(0.0, min(self.duration, seconds))
            mode = "absolute+exact" if exact else "absolute+keyframes"
            self.player.command_async("seek", f"{seconds:.6f}", mode)

    def step(self, forward):
        """Pause and move by one frame."""
        if self.duration:
            self.player.command_async("frame-step" if forward else "frame-back-step")

    # View

    def reset_view(self):
        self.yaw = self.pitch = 0.0
        self.fov = DEFAULT_FOV
        self.update()

    def toggle_eye(self):
        self.right_eye = not self.right_eye
        self.update()

    def toggle_flattened(self):
        """Switch between the flattened view and the raw frame."""
        self.flattened = not self.flattened and self.lens is not None
        self.update()

    def mousePressEvent(self, event):
        self.clicked.emit()
        if event.button() == Qt.LeftButton:
            self._last_mouse = event.position()

    def mouseMoveEvent(self, event):
        if self._last_mouse is None or not self.flattened:
            return
        moved = event.position() - self._last_mouse
        self._last_mouse = event.position()
        degrees = self.fov / max(self.height(), 1)
        self.yaw = max(-95.0, min(95.0, self.yaw - moved.x() * degrees))
        self.pitch = max(-90.0, min(90.0, self.pitch + moved.y() * degrees))
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._last_mouse = None

    def wheelEvent(self, event):
        zoom = 0.9 ** (event.angleDelta().y() / 120)
        self.fov = max(MIN_FOV, min(MAX_FOV, self.fov * zoom))
        self.update()
        event.accept()

    # Rendering

    def initializeGL(self):
        self._program = QOpenGLShaderProgram(self)
        for kind, source in (
            (QOpenGLShader.Vertex, VERTEX_SHADER),
            (QOpenGLShader.Fragment, FRAGMENT_SHADER),
        ):
            if not self._program.addShaderFromSourceCode(kind, source):
                raise RuntimeError(self._program.log())
        if not self._program.link():
            raise RuntimeError(self._program.log())
        self._vertex_array = QOpenGLVertexArrayObject(self)
        self._vertex_array.create()

        def get_address(_context, name):
            address = QOpenGLContext.currentContext().getProcAddress(name)
            return int(address) if address else 0

        self._get_address = mpv.MpvGlGetProcAddressFn(get_address)
        self._render_context = mpv.MpvRenderContext(
            self.player,
            "opengl",
            opengl_init_params={"get_proc_address": self._get_address},
        )
        self._render_context.update_cb = self._frame_ready.emit

    @Slot()
    def _on_frame_ready(self):
        self.update()

    def _on_frame_swapped(self):
        if self._render_context:
            self._render_context.report_swap()

    def _render_video(self, gl):
        """Draw mpv's current frame into a texture."""
        new_frame = self._render_context.update()
        width, height = self._size
        scale = min(1.0, MAX_TEXTURE_WIDTH / width)
        width, height = round(width * scale), round(height * scale)
        size = self._framebuffer and self._framebuffer.size().toTuple()
        if size != (width, height):
            self._framebuffer = QOpenGLFramebufferObject(
                width,
                height,
                QOpenGLFramebufferObject.NoAttachment,
                GL_TEXTURE_2D,
                GL_RGBA8,
            )
            new_frame = True
        if not new_frame:
            return
        self._render_context.render(
            opengl_fbo={
                "fbo": self._framebuffer.handle(),
                "w": width,
                "h": height,
                "internal_format": GL_RGBA8,
            },
            flip_y=False,
            block_for_target_time=False,
        )
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, self._framebuffer.texture())
        for name, value in (
            (GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR),
            (GL_TEXTURE_MAG_FILTER, GL_LINEAR),
            (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE),
            (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE),
        ):
            gl.glTexParameteri(GL_TEXTURE_2D, name, value)
        gl.glGenerateMipmap(GL_TEXTURE_2D)

    def paintGL(self):
        gl = QOpenGLContext.currentContext().functions()
        self._render_video(gl)

        ratio = self.devicePixelRatioF()
        width, height = round(self.width() * ratio), round(self.height() * ratio)
        gl.glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())
        gl.glViewport(0, 0, width, height)
        for state in (GL_BLEND, GL_CULL_FACE, GL_DEPTH_TEST, GL_SCISSOR_TEST):
            gl.glDisable(state)
        gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT)
        if not self._framebuffer:
            return

        program = self._program
        program.bind()
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, self._framebuffer.texture())
        program.setUniformValue1i("video", 0)
        program.setUniformValue1i("flatten_view", int(self.flattened))
        for name, value in (
            ("eye", float(self.right_eye)),
            ("lens", math.radians(self.lens or 0)),
            ("yaw", math.radians(self.yaw)),
            ("pitch", math.radians(self.pitch)),
            ("view_scale", math.tan(math.radians(self.fov / 2))),
            ("aspect", width / max(height, 1)),
            ("video_aspect", self._size[0] / self._size[1]),
        ):
            program.setUniformValue1f(name, value)
        self._vertex_array.bind()
        gl.glDrawArrays(GL_TRIANGLES, 0, 3)
        self._vertex_array.release()
        gl.glBindTexture(GL_TEXTURE_2D, 0)
        program.release()

    def cleanup(self):
        """Release the player. The widget cannot be used afterwards."""
        if self._render_context:
            self.makeCurrent()
            self._render_context.free()
            self._render_context = None
            self._framebuffer = None
            self.doneCurrent()
        self.player.terminate()
