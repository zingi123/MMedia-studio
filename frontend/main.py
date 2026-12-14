"""New front end: only two buttons. Run:  python -m frontend.main   (from the MediaStudio_Normal folder)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import normal  # noqa  (sets paths + own settings folder)
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

from frontend.normal_page import NormalPage
from frontend.premium_page import PremiumPage


class Home(QWidget):
    def __init__(self, go_normal, go_premium):
        super().__init__()
        v = QVBoxLayout(self)
        v.addStretch(1)
        t = QLabel("<h1>MediaStudio</h1><p>ដាក់សំឡេងខ្មែរលើវីដេអូចិន</p>"); t.setAlignment(Qt.AlignCenter); v.addWidget(t)
        self.normal = QPushButton("Auto Batch Dub — Normal\nស្រាល · Piseth · ខ្មែរធម្មជាតិ · Hook title + Drive")
        self.normal.setMinimumHeight(90); self.normal.clicked.connect(go_normal)
        self.premium = QPushButton("Auto Batch Dub — Premium\nសំឡេងមនុស្សពិត (clone) · តួអង្គ ប្រុស/ស្រី · អារម្មណ៍ស្រាល · HF token វិល")
        self.premium.setMinimumHeight(90); self.premium.clicked.connect(go_premium)
        v.addWidget(self.normal); v.addWidget(self.premium); v.addStretch(2)


class Window(QStackedWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MediaStudio")
        self.home = Home(lambda: self.setCurrentWidget(self.page), lambda: self.setCurrentWidget(self.ppage))
        self.page = NormalPage(on_back=lambda: self.setCurrentWidget(self.home))
        self.ppage = PremiumPage(on_back=lambda: self.setCurrentWidget(self.home))
        self.addWidget(self.home); self.addWidget(self.page); self.addWidget(self.ppage)
        self.resize(760, 900)


def main():
    app = QApplication(sys.argv)
    w = Window(); w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
