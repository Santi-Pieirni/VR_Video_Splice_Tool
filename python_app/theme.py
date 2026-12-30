"""Colours and the application style sheet, all in one place."""

BACKGROUND = "#1f2933"
PANEL = "#161d24"
TRACK = "#2a343f"
BORDER = "#3d4c5a"
CONTROL, CONTROL_HOVER, CONTROL_PRESSED = "#2c3844", "#384756", "#445567"
TEXT, MUTED, DISABLED = "#e6edf3", "#9aa9b6", "#667481"

# Purple: segments and exporting them. Green: play, and what will be exported.
ACCENT, ACCENT_HOVER, ACCENT_PRESSED = "#6c5ce7", "#7b6cf0", "#5849c7"
SEGMENT_EDGE = "#a99ff5"
SELECTED_ROW = "#2d3150"
PLAY, PLAY_HOVER, PLAY_PRESSED = "#1f8f50", "#25a55d", "#187341"
EXPORTED = "#2ecc71"
DANGER, DANGER_TEXT = "#c0392b", "#ff8a7d"
PLAYHEAD, IN_POINT = "#ffff00", "#ffc800"

STYLE_SHEET = f"""
QMainWindow, QMainWindow > QWidget, QDialog {{
    background-color: {BACKGROUND};
}}
QLabel {{
    color: {TEXT};
}}
QToolTip {{
    background-color: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px;
}}

QPushButton {{
    background-color: {CONTROL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 6px 12px;
    font-size: 13px;
    font-weight: bold;
}}
QPushButton:hover {{
    background-color: {CONTROL_HOVER};
}}
QPushButton:pressed {{
    background-color: {CONTROL_PRESSED};
}}
QPushButton:focus {{
    border-color: {MUTED};
}}
QPushButton:disabled {{
    background-color: {BACKGROUND};
    color: {DISABLED};
}}

#playButton {{
    background-color: {PLAY};
    border-color: {PLAY};
    color: white;
}}
#playButton:hover {{
    background-color: {PLAY_HOVER};
}}
#playButton:pressed {{
    background-color: {PLAY_PRESSED};
}}

#processButton {{
    font-size: 14px;
}}
#processButton:enabled {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: white;
}}
#processButton:enabled:hover {{
    background-color: {ACCENT_HOVER};
}}
#processButton:enabled:pressed {{
    background-color: {ACCENT_PRESSED};
}}

#viewButton, #sortSegmentsButton, #deleteSegmentButton, #clearSegmentsButton {{
    padding: 4px 12px;
    font-size: 12px;
    font-weight: normal;
}}
#clearSegmentsButton {{
    color: {DANGER_TEXT};
}}
#clearSegmentsButton:hover {{
    background-color: {DANGER};
    border-color: {DANGER};
    color: white;
}}
#helpButton {{
    padding: 6px 0;
}}

#timeContainer, #selectedFileLabel {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 4px;
}}
#timeLabel {{
    font-size: 14px;
    font-weight: bold;
}}
#selectedFileLabel {{
    padding: 6px 10px;
    font-size: 13px;
}}
#videoPlaceholder {{
    color: {MUTED};
    font-size: 18px;
}}
#statusLabel {{
    font-size: 12px;
}}

#segmentsHeader {{
    font-size: 14px;
    font-weight: bold;
}}
#segmentList, #segmentsEmpty {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 4px;
    outline: none;
}}
#segmentsEmpty {{
    color: {MUTED};
    font-size: 13px;
}}
#segmentList::item {{
    border-bottom: 1px solid {BORDER};
}}
#segmentList::item:hover {{
    background-color: {CONTROL};
}}
#segmentList::item:selected {{
    background-color: {SELECTED_ROW};
}}
#segmentNumber {{
    background-color: {ACCENT};
    border-radius: 4px;
    color: white;
    font-size: 12px;
    font-weight: bold;
}}
#segmentTimes {{
    font-size: 15px;
    font-weight: bold;
}}
#segmentLength {{
    font-size: 13px;
}}
#segmentCount {{
    color: {MUTED};
    font-size: 13px;
}}
#segmentTotal {{
    font-size: 13px;
    font-weight: bold;
}}
#segmentExport {{
    color: {MUTED};
    font-size: 12px;
}}

QSplitter::handle {{
    background-color: {BORDER};
    border-radius: 2px;
    margin: 0 3px;
}}
QSplitter::handle:hover {{
    background-color: {MUTED};
}}

QScrollBar:horizontal {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
    height: 14px;
}}
QScrollBar::handle:horizontal {{
    background-color: {DISABLED};
    border-radius: 4px;
    margin: 2px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {MUTED};
}}
QScrollBar::handle:horizontal:disabled {{
    background-color: {TRACK};
}}
QScrollBar:vertical {{
    background-color: {PANEL};
    width: 12px;
}}
QScrollBar::handle:vertical {{
    background-color: {DISABLED};
    border-radius: 4px;
    margin: 2px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {MUTED};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
}}

QProgressBar {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 4px;
    color: white;
    font-size: 11px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 3px;
}}

#dragLabel {{
    background-color: {CONTROL};
    border-radius: 3px;
    color: white;
    font-size: 11px;
    padding: 2px 6px;
}}
"""
