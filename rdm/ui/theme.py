DARK = """
* { font-family: "Segoe UI", "Noto Sans", Arial; font-size: 10pt; }
QMainWindow, QDialog, QWidget#central { background: #15181e; color: #e6e9ef; }
QWidget { color: #e6e9ef; }
QToolBar { background: #1c2029; border: 0; border-bottom: 1px solid #2a2f3a; padding: 6px; spacing: 4px; }
QToolBar QToolButton { background: transparent; border: 0; border-radius: 6px; padding: 6px 10px; color: #e6e9ef; }
QToolBar QToolButton:hover { background: #2a3040; }
QToolBar QToolButton:pressed { background: #1f8ef1; }
QTreeWidget#side { background: #1a1d24; border: 0; border-right: 1px solid #2a2f3a; padding: 6px 0; outline: 0; }
QTreeWidget#side::item { padding: 6px 8px; border-radius: 5px; margin: 1px 6px; }
QTreeWidget#side::item:selected { background: #1f8ef1; color: white; }
QTreeWidget#side::item:hover:!selected { background: #252a35; }
QTableView { background: #15181e; alternate-background-color: #181c23; border: 0; gridline-color: transparent;
             selection-background-color: #23406a; selection-color: white; outline: 0; }
QTableView::item { padding: 4px; border: 0; }
QHeaderView::section { background: #1c2029; color: #9aa3b2; border: 0; border-bottom: 1px solid #2a2f3a;
                       padding: 6px; font-weight: 600; }
QLineEdit, QPlainTextEdit, QSpinBox, QComboBox, QTimeEdit {
    background: #1f232c; border: 1px solid #2f3542; border-radius: 6px; padding: 5px 8px; color: #e6e9ef;
    selection-background-color: #1f8ef1; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus { border: 1px solid #1f8ef1; }
QComboBox QAbstractItemView { background: #1f232c; border: 1px solid #2f3542; selection-background-color: #1f8ef1; }
QPushButton { background: #2a3040; border: 0; border-radius: 6px; padding: 7px 16px; color: #e6e9ef; }
QPushButton:hover { background: #343b4e; }
QPushButton#primary { background: #1f8ef1; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #3aa0ff; }
QPushButton:disabled { background: #22262f; color: #666e7d; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #4a5263; background: #1f232c; }
QCheckBox::indicator:hover { border: 1px solid #1f8ef1; }
QCheckBox::indicator:checked { background: #1f8ef1; border: 3px solid #1f232c; outline: 0; }
QCheckBox::indicator:disabled { background: #22262f; border: 1px solid #333a47; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { width: 0px; border: 0; }
QStatusBar { background: #1c2029; color: #9aa3b2; border-top: 1px solid #2a2f3a; }
QStatusBar QLabel { color: #9aa3b2; padding: 0 8px; }
QMenu { background: #1f232c; border: 1px solid #2f3542; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 4px; }
QMenu::item:selected { background: #1f8ef1; }
QMenu::separator { height: 1px; background: #2f3542; margin: 4px 6px; }
QTabWidget::pane { border: 1px solid #2a2f3a; border-radius: 6px; top: -1px; }
QTabBar::tab { background: #1c2029; padding: 7px 14px; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }
QTabBar::tab:selected { background: #1f8ef1; color: white; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #2f3542; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #2f3542; border-radius: 5px; min-width: 30px; }
QGroupBox { border: 1px solid #2a2f3a; border-radius: 6px; margin-top: 10px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #9aa3b2; }
QLabel#hint { color: #9aa3b2; }
QLabel#title { font-size: 13pt; font-weight: 600; }
QProgressBar { background: #242936; border: 0; border-radius: 4px; text-align: center; color: white; height: 14px; }
QProgressBar::chunk { background: #1f8ef1; border-radius: 4px; }
"""

LIGHT = """
* { font-family: "Segoe UI", "Noto Sans", Arial; font-size: 10pt; }
QToolBar { background: #f4f6fa; border: 0; border-bottom: 1px solid #dde2ea; padding: 6px; }
QToolBar QToolButton { border-radius: 6px; padding: 6px 10px; }
QToolBar QToolButton:hover { background: #e2e8f2; }
QTreeWidget#side { background: #f7f8fb; border: 0; border-right: 1px solid #dde2ea; padding: 6px 0; }
QTreeWidget#side::item { padding: 6px 8px; border-radius: 5px; margin: 1px 6px; }
QTreeWidget#side::item:selected { background: #1f8ef1; color: white; }
QTableView { border: 0; selection-background-color: #cfe4fb; selection-color: black; alternate-background-color: #f8f9fc; }
QHeaderView::section { background: #f4f6fa; border: 0; border-bottom: 1px solid #dde2ea; padding: 6px; font-weight: 600; }
QPushButton#primary { background: #1f8ef1; color: white; font-weight: 600; border-radius: 6px; padding: 7px 16px; }
QLabel#hint { color: #667085; }
QLabel#title { font-size: 13pt; font-weight: 600; }
"""
