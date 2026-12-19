STYLE = """
QWidget { color: #edf2f9; font-size: 14px; }
QDialog, QWidget#main, QWidget#preferencesViewport, QWidget#preferencesBody,
QMenu, QMessageBox { background: #101318; }
QLabel { background: transparent; }
QLabel#heading { font-size: 19px; font-weight: 700; }
QLabel#units { font-size: 19px; font-weight: 700; color: #bac7d7; }
QLabel#hint { font-size: 12px; color: #a8b5c6; }
QLabel#kicker { font-size: 11px; color: #a4b1c3; font-weight: 600; letter-spacing: 1.3px; }
QLabel#big { font-size: 54px; font-weight: 600; }
QLabel#pill { font-size: 11px; font-weight: bold; letter-spacing: 1px;
  background: #343029; color: #ffcb74; border-radius: 5px; padding: 5px 9px; }
QFrame#card { background: #1b2029; border: 1px solid #2b323d; border-radius: 13px; }
QPushButton, QComboBox, QDoubleSpinBox {
  border: 1px solid #39424f; background: #262d37; padding: 7px 11px;
  font-weight: 600; border-radius: 7px; min-height: 19px;
}
QPushButton:hover { background: #333e4a; border-color: #536677; }
QPushButton:pressed { background: #13191f; }
QPushButton:disabled { color: #778295; background: #1d222b; border-color: #2e3540; }
QPushButton#primary, QPushButton:checked { color: #0f2821; border-color: #6be6bc; background: #6be6bc; }
QPushButton#primary:hover, QPushButton:checked:hover { background: #9ff3d6; }
QPushButton#primary:disabled { color: #9fbcaf; background: #263631; border-color: #334941; }
QPushButton#minus { font-size: 22px; }
QPushButton#chip { font-size: 12px; min-height: 14px; padding: 4px 7px; }
QPushButton#monitorAction { min-height: 20px; padding: 5px 12px; }
QPushButton#mute:checked { color: #33111b; background: #ff8a97; border-color: #ff8a97; }
QPushButton#dim:checked { color: #332516; background: #f6bf5d; border-color: #f6bf5d; }
QPushButton#bar { padding: 7px 9px; }
QMenu::item { padding: 7px 18px; }
QMenu::item:disabled { color: #788493; }
QMenu::item:selected { background: #33404c; }
QComboBox QAbstractItemView, QToolTip { background: #232a34; color: #edf2f9; }
QComboBox QLineEdit, QDoubleSpinBox QLineEdit { background: transparent; }
/* Pair the app's light text with dark surfaces in Qt's file and input dialogs.
   Native file choosers keep the system appearance. */
QFileDialog QAbstractItemView, QFileDialog QLineEdit, QInputDialog QLineEdit,
QInputDialog QSpinBox {
  color: #edf2f9; background-color: #1b2029;
  selection-color: #ffffff; selection-background-color: #286d91;
}
QFileDialog QListView, QFileDialog QTreeView {
  alternate-background-color: #222a35; border: 1px solid #39424f;
}
QFileDialog QListView:focus, QFileDialog QTreeView:focus { border-color: #a5d9ff; }
QFileDialog QHeaderView::section {
  background: #2b3542; color: #edf2f9; padding: 3px 0;
  border: 0; border-right: 1px solid #485568;
}
QFileDialog QHeaderView::section:hover { background: #394657; }
QFileDialog QLineEdit#fileNameEdit, QInputDialog QLineEdit {
  border: 1px solid #536677; border-radius: 5px; padding: 5px 7px;
}
QFileDialog QLineEdit#fileNameEdit:focus, QInputDialog QLineEdit:focus {
  border-color: #a5d9ff;
}
QInputDialog QSpinBox { min-height: 30px; }
QInputDialog QSpinBox QLineEdit { border: 0; padding: 0; background: transparent; }
QFileDialog QComboBox { combobox-popup: 0; }
QFileDialog QComboBox QAbstractItemView::item { min-height: 25px; }
QFileDialog QComboBox QAbstractItemView::item:selected { background: #286d91; color: white; }
QFileDialog QToolButton {
  background-color: #586a7c; border: 1px solid #63798e; border-radius: 4px;
}
QFileDialog QToolButton:disabled { background-color: #1b2029; border-color: #2b3542; }
QFileDialog QToolButton:checked { background-color: #286d91; border-color: #a5d9ff; }
QFileDialog QToolButton:hover, QFileDialog QToolButton:focus { border-color: #6be6bc; }
QCheckBox { spacing: 9px; }
QCheckBox::indicator { border: 1px solid #586475; border-radius: 4px;
  background: #252c38; width: 16px; height: 16px; }
QCheckBox::indicator:checked { background: #6be6bc; border-color: #6be6bc; }
/* Replace padding with the focus ring so Tab leaves all control bounds stable. */
QPushButton:focus, QDoubleSpinBox:focus, QComboBox:focus {
  border: 2px solid #a5d9ff; padding: 6px 10px;
}
QPushButton#bar:focus { padding: 6px 8px; }
QPushButton#chip:focus { padding: 3px 6px; }
QPushButton#monitorAction:focus { padding: 4px 11px; }
QPushButton#primary:focus, QPushButton:checked:focus,
QPushButton#mute:checked:focus, QPushButton#dim:checked:focus { border-color: #283775; }
QCheckBox:focus { color: #a5d9ff; }
QCheckBox:focus::indicator { border-color: #a5d9ff; }
"""
