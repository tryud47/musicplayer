import sys
import os
import json
import random
import logging

from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QFileDialog,
    QMessageBox,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QLabel,
    QPushButton,
    QSlider,
    QLineEdit,
    QVBoxLayout,
    QHBoxLayout,
    QTabWidget,
    QDialog,
    QFormLayout,
    QAbstractItemView,
    QInputDialog
)

from PyQt6.QtCore import (
    Qt,
    QObject,
    pyqtSignal,
    QTimer
)

from PyQt6.QtGui import (
    QAction,
    QPixmap
)

import vlc
import requests

from mutagen import File as MutagenFile
from mutagen.id3 import ID3

from yandex_music import Client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

PLAYLIST_FILE   = "playlists.json"
RADIO_FILE      = "radio_stations.json"
SETTINGS_FILE   = "settings.json"
TOKEN_FILE      = "token.dat"

SUPPORTED_FORMATS = (".mp3", ".wav", ".flac", ".aac", ".ogg")

DEFAULT_RADIOS = [
    {"name": "Record Dance Radio", "url": "https://air.radiorecord.ru:805/dc_320"},
    {"name": "Europa Plus",        "url": "http://ep256.hostingradio.ru:8052/europaplus256.mp3"},
    {"name": "Relax FM",           "url": "http://ic7.101.ru:8000/v13_1"},
]

class Track:
    def __init__(self, path=""):
        self.path     = path
        self.title    = ""
        self.artist   = "Unknown"
        self.album    = "Unknown"
        self.genre    = "Unknown"
        self.duration = 0
        self.cover    = None

    def duration_string(self):
        minutes = self.duration // 60
        seconds = self.duration % 60
        return f"{minutes:02}:{seconds:02}"


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Авторизация Яндекс Музыки")

        layout = QFormLayout()

        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Вставьте токен Яндекс Музыки")
        layout.addRow("Токен:", self.token_edit)

        btn = QPushButton("Войти")
        btn.clicked.connect(self.accept)
        layout.addWidget(btn)

        self.setLayout(layout)

    def token(self):
        return self.token_edit.text().strip()


class SettingsService:
    @staticmethod
    def load():
        if not os.path.exists(SETTINGS_FILE):
            return {}
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Не удалось загрузить настройки: {e}")
            return {}

    @staticmethod
    def save(data):
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Не удалось сохранить настройки: {e}")


class AuthService:
    @staticmethod
    def save_token(token):
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(token)

    @staticmethod
    def load_token():
        if not os.path.exists(TOKEN_FILE):
            return None
        with open(TOKEN_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()

    @staticmethod
    def logout():
        if os.path.exists(TOKEN_FILE):
            os.remove(TOKEN_FILE)


class YandexService:
    def __init__(self):
        self.client = None

    def login(self, token):
        self.client = Client(token).init()
        AuthService.save_token(token)
        return self.client

    def logout(self):
        AuthService.logout()
        self.client = None

    def search(self, text):
        if not self.client:
            return []
        result = self.client.search(text, type_="track")
        if not result.tracks:
            return []
        return result.tracks.results

    def likes(self):
        if not self.client:
            return []
        return self.client.users_likes_tracks().fetch_tracks()

    def playlists(self):
        if not self.client:
            return []
        return self.client.users_playlists_list()

    def chart(self):
        if not self.client:
            return []
        chart = self.client.chart("world")
        return chart.chart.tracks


class AudioService:
    def __init__(self):
        self.instance = vlc.Instance()
        self.player   = self.instance.media_player_new()

    def play(self, path):
        media = self.instance.media_new(path)
        self.player.set_media(media)
        self.player.play()

    def resume(self):
        self.player.play()

    def pause(self):
        self.player.pause()

    def stop(self):
        self.player.stop()

    def volume(self, value):
        self.player.audio_set_volume(value)

    def seek(self, seconds):
        self.player.set_time(seconds * 1000)

    def position(self):
        t = self.player.get_time()
        return t // 1000 if t >= 0 else 0

    def state(self):
        return self.player.get_state()

    def is_paused(self):
        return self.player.get_state() == vlc.State.Paused


class PlaylistService:
    @staticmethod
    def load():
        if not os.path.exists(PLAYLIST_FILE):
            return {}
        try:
            with open(PLAYLIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Не удалось загрузить плейлисты: {e}")
            return {}

    @staticmethod
    def save(playlists):
        try:
            with open(PLAYLIST_FILE, "w", encoding="utf-8") as f:
                json.dump(playlists, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Не удалось сохранить плейлисты: {e}")


class PlayerVM(QObject):
    track_changed        = pyqtSignal(object)
    queue_changed        = pyqtSignal()
    position_changed     = pyqtSignal(int, int)
    radio_changed        = pyqtSignal()
    playlists_changed    = pyqtSignal()
    theme_changed        = pyqtSignal(str)
    yandex_login_success = pyqtSignal()
    yandex_login_failed  = pyqtSignal(str)
    play_state_changed   = pyqtSignal(bool)

    REPEAT_NONE     = 0
    REPEAT_TRACK    = 1
    REPEAT_PLAYLIST = 2

    def __init__(self):
        super().__init__()
        self.audio     = AudioService()
        self.yandex    = YandexService()

        self.tracks          = []
        self.filtered_tracks = []
        self.queue           = []
        self.playlists       = PlaylistService.load()
        self.radio_stations  = []

        self.current_track  = None
        self.current_index  = -1
        self.shuffle        = False
        self.repeat_mode    = self.REPEAT_NONE
        self._is_playing    = False

        settings = SettingsService.load()
        self.current_theme  = settings.get("theme",  "dark")
        self.current_volume = settings.get("volume", 70)

        self.load_radios()
        self.auto_login()

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_position)
        self.timer.start(500)

    def auto_login(self):
        token = AuthService.load_token()
        if not token:
            return
        try:
            self.yandex.login(token)
            self.yandex_login_success.emit()
        except Exception as e:
            logger.warning(f"Автовход не удался: {e}")

    def create_track(self, path):
        track = Track(path)
        track.title = os.path.basename(path)
        try:
            audio = MutagenFile(path, easy=True)
            if audio:
                track.duration = int(audio.info.length)
                track.title    = audio.get("title",  [track.title])[0]
                track.artist   = audio.get("artist", ["Unknown"])[0]
                track.album    = audio.get("album",  ["Unknown"])[0]
                track.genre    = audio.get("genre",  ["Unknown"])[0]
        except Exception as e:
            logger.warning(f"Не удалось прочитать теги для {path}: {e}")

        self.load_cover(track)
        return track

    def load_cover(self, track):
        if not track.path or not os.path.exists(track.path):
            return
        try:
            audio = ID3(track.path)
            for tag in audio.values():
                if tag.FrameID == "APIC":
                    pix = QPixmap()
                    pix.loadFromData(tag.data)
                    track.cover = pix
                    return
        except Exception as e:
            logger.debug(f"Обложка не найдена для {track.path}: {e}")

    def scan_folder(self, folder):
        self.tracks.clear()
        for root, _, files in os.walk(folder):
            for file in files:
                if file.lower().endswith(SUPPORTED_FORMATS):
                    path = os.path.join(root, file)
                    self.tracks.append(self.create_track(path))
        self.filtered_tracks = self.tracks.copy()

    def add_file(self, path):
        if not os.path.exists(path):
            return
        self.tracks.append(self.create_track(path))
        self.filtered_tracks = self.tracks.copy()

    def add_to_queue(self, track):
        self.queue.append(track)
        self.queue_changed.emit()

    def clear_queue(self):
        self.queue.clear()
        self.current_index = -1
        self.queue_changed.emit()

    def add_to_queue_and_play(self, track):
        if track not in self.queue:
            self.add_to_queue(track)
        self.play(self.queue.index(track))

    def play(self, index):
        if not self.queue or index < 0 or index >= len(self.queue):
            return
        self.current_index = index
        self.current_track = self.queue[index]
        self.audio.play(self.current_track.path)
        self._is_playing = True
        self.track_changed.emit(self.current_track)
        self.play_state_changed.emit(True)
        self.save_last_track()

    def toggle_play_pause(self):
        if not self.current_track:
            return
        if self._is_playing:
            self.audio.pause()
            self._is_playing = False
            self.play_state_changed.emit(False)
        else:
            self.audio.resume()
            self._is_playing = True
            self.play_state_changed.emit(True)

    def pause(self):
        self.audio.pause()
        self._is_playing = False
        self.play_state_changed.emit(False)

    def stop(self):
        self.audio.stop()
        self._is_playing = False
        self.play_state_changed.emit(False)

    def set_volume(self, value):
        self.current_volume = value
        self.audio.volume(value)
        self.save_settings()

    def seek(self, seconds):
        self.audio.seek(seconds)

    def next(self):
        if not self.queue:
            return
        if self.repeat_mode == self.REPEAT_TRACK:
            self.play(self.current_index)
            return
        if self.shuffle:
            self.play(random.randint(0, len(self.queue) - 1))
            return
        nxt = self.current_index + 1
        if nxt < len(self.queue):
            self.play(nxt)
            return
        if self.repeat_mode == self.REPEAT_PLAYLIST:
            self.play(0)

    def prev(self):
        if self.current_index > 0:
            self.play(self.current_index - 1)

    def update_position(self):
        if not self.current_track:
            return
        try:
            current = self.audio.position()
            total   = self.current_track.duration
            self.position_changed.emit(current, total)
            if self.audio.state() == vlc.State.Ended:
                self._is_playing = False
                self.next()
        except Exception as e:
            logger.debug(f"Ошибка обновления позиции: {e}")

    def create_playlist(self, name):
        if name not in self.playlists:
            self.playlists[name] = []
            PlaylistService.save(self.playlists)
            self.playlists_changed.emit()

    def delete_playlist(self, name):
        if name in self.playlists:
            del self.playlists[name]
            PlaylistService.save(self.playlists)
            self.playlists_changed.emit()

    def add_to_playlist(self, name, track):
        if name not in self.playlists:
            self.playlists[name] = []
        if track.path not in self.playlists[name]:
            self.playlists[name].append(track.path)
        PlaylistService.save(self.playlists)
        self.playlists_changed.emit()

    def get_playlist_tracks(self, name):
        result = []
        for path in self.playlists.get(name, []):
            if os.path.exists(path):
                result.append(self.create_track(path))
        return result

    def export_playlist(self, playlist_name, export_path):
        tracks = self.playlists.get(playlist_name, [])
        with open(export_path, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for path in tracks:
                f.write(path + "\n")

    def load_radios(self):
        if os.path.exists(RADIO_FILE):
            try:
                with open(RADIO_FILE, "r", encoding="utf-8") as f:
                    self.radio_stations = json.load(f)
            except Exception as e:
                logger.warning(f"Не удалось загрузить радиостанции: {e}")
                self.radio_stations = DEFAULT_RADIOS.copy()
        else:
            self.radio_stations = DEFAULT_RADIOS.copy()
            self.save_radios()

    def save_radios(self):
        try:
            with open(RADIO_FILE, "w", encoding="utf-8") as f:
                json.dump(self.radio_stations, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Не удалось сохранить радиостанции: {e}")

    def add_radio_station(self, name, url):
        self.radio_stations.append({"name": name, "url": url})
        self.save_radios()
        self.radio_changed.emit()

    def play_radio(self, url, name):
        try:
            media = self.audio.instance.media_new(url)
            self.audio.player.set_media(media)
            self.audio.player.play()

            radio_track        = Track()
            radio_track.title  = name
            radio_track.artist = "Internet Radio"

            self.current_track = radio_track
            self._is_playing   = True
            self.track_changed.emit(radio_track)
            self.play_state_changed.emit(True)
        except Exception as e:
            logger.error(f"Ошибка воспроизведения радио: {e}")

    def import_m3u(self, path):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("http"):
                        self.radio_stations.append(
                            {"name": "Imported Radio", "url": line}
                        )
            self.save_radios()
            self.radio_changed.emit()
        except Exception as e:
            logger.error(f"Ошибка импорта M3U: {e}")

    def save_settings(self):
        SettingsService.save({
            "theme":      self.current_theme,
            "volume":     self.current_volume,
            "last_track": (self.current_track.path if self.current_track else ""),
        })

    def save_last_track(self):
        self.save_settings()

    def set_theme(self, theme):
        self.current_theme = theme
        self.save_settings()
        self.theme_changed.emit(theme)

    def toggle_shuffle(self):
        self.shuffle = not self.shuffle
        return self.shuffle

    def toggle_repeat_track(self):
        if self.repeat_mode == self.REPEAT_TRACK:
            self.repeat_mode = self.REPEAT_NONE
        else:
            self.repeat_mode = self.REPEAT_TRACK
        return self.repeat_mode

    def toggle_repeat_playlist(self):
        if self.repeat_mode == self.REPEAT_PLAYLIST:
            self.repeat_mode = self.REPEAT_NONE
        else:
            self.repeat_mode = self.REPEAT_PLAYLIST
        return self.repeat_mode

    def login_yandex(self, token):
        try:
            self.yandex.login(token)
            self.yandex_login_success.emit()
            return True
        except Exception as e:
            self.yandex_login_failed.emit(str(e))
            return False

    def logout_yandex(self):
        self.yandex.logout()

    def search_yandex(self, text):
        return self.yandex.search(text)

    def get_yandex_likes(self):
        try:
            return self.yandex.likes()
        except Exception as e:
            logger.error(f"Ошибка получения лайков: {e}")
            return []

    def get_yandex_playlists(self):
        try:
            return self.yandex.playlists()
        except Exception as e:
            logger.error(f"Ошибка получения плейлистов: {e}")
            return []

    def get_yandex_chart(self):
        try:
            return self.yandex.chart()
        except Exception as e:
            logger.error(f"Ошибка получения чарта: {e}")
            return []

LIGHT_THEME = """
QMainWindow { background: #f0f0f0; }
QWidget     { background: #f0f0f0; color: black; }
QPushButton { padding: 6px; background: #e0e0e0; border: 1px solid #bbb; border-radius: 4px; }
QPushButton:hover   { background: #d0d0d0; }
QPushButton:pressed { background: #b0b0b0; }
QTableWidget { background: white; }
QListWidget  { background: white; }
QLineEdit    { background: white; border: 1px solid #bbb; border-radius: 4px; padding: 4px; }
QSlider::groove:horizontal { height: 4px; background: #ccc; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -5px 0; background: #555; border-radius: 7px; }
"""

DARK_THEME = """
QMainWindow { background: #1e1e2e; }
QWidget     { background: #1e1e2e; color: #cdd6f4; }
QPushButton { padding: 6px; background: #313244; border: 1px solid #45475a; border-radius: 4px; color: #cdd6f4; }
QPushButton:hover   { background: #45475a; }
QPushButton:pressed { background: #585b70; }
QTableWidget { background: #181825; color: #cdd6f4; gridline-color: #313244; }
QListWidget  { background: #181825; color: #cdd6f4; }
QLineEdit    { background: #313244; color: #cdd6f4; border: 1px solid #45475a; border-radius: 4px; padding: 4px; }
QTabBar::tab { background: #313244; color: #cdd6f4; padding: 8px 16px; }
QTabBar::tab:selected { background: #45475a; }
QSlider::groove:horizontal { height: 4px; background: #45475a; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -5px 0; background: #89b4fa; border-radius: 7px; }
"""

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.vm = PlayerVM()
        self.setWindowTitle("Ultimate Music Player")
        self.resize(1600, 900)

        self.build_ui()
        self.connect_signals()
        self.refresh_library()
        self.refresh_playlists()
        self.refresh_radios()
        self.apply_theme(self.vm.current_theme)
        self.volume_slider.setValue(self.vm.current_volume)

    def connect_signals(self):
        self.vm.track_changed.connect(self.update_now_playing)
        self.vm.queue_changed.connect(self.update_queue)
        self.vm.position_changed.connect(self.update_progress)
        self.vm.radio_changed.connect(self.refresh_radios)
        self.vm.playlists_changed.connect(self.refresh_playlists)
        self.vm.theme_changed.connect(self.apply_theme)
        # ИСПРАВЛЕНИЕ: подключаем сигнал состояния воспроизведения
        self.vm.play_state_changed.connect(self.update_play_button)

    def build_ui(self):
        self.build_menu()

        root = QWidget()
        self.setCentralWidget(root)

        main_layout = QVBoxLayout(root)

        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        self.build_library_tab()
        self.build_radio_tab()
        self.build_yandex_tab()
        self.build_bottom_bar(main_layout)

    def build_menu(self):
        menu = self.menuBar()

        file_menu   = menu.addMenu("Файл")
        theme_menu  = menu.addMenu("Тема")
        yandex_menu = menu.addMenu("Яндекс Музыка")

        act_open_folder = QAction("Добавить папку", self)
        act_open_folder.triggered.connect(self.load_folder)
        file_menu.addAction(act_open_folder)

        act_open_file = QAction("Добавить файл", self)
        act_open_file.triggered.connect(self.load_file)
        file_menu.addAction(act_open_file)

        light_action = QAction("Светлая", self)
        light_action.triggered.connect(lambda: self.vm.set_theme("light"))
        theme_menu.addAction(light_action)

        dark_action = QAction("Темная", self)
        dark_action.triggered.connect(lambda: self.vm.set_theme("dark"))
        theme_menu.addAction(dark_action)

        login_action = QAction("Авторизация", self)
        login_action.triggered.connect(self.login_yandex)
        yandex_menu.addAction(login_action)

        logout_action = QAction("Выход", self)
        logout_action.triggered.connect(self.vm.logout_yandex)
        yandex_menu.addAction(logout_action)

    def build_library_tab(self):
        page   = QWidget()
        layout = QHBoxLayout(page)
        self.tabs.addTab(page, "Библиотека")

        left = QVBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск...")
        self.search_edit.textChanged.connect(self.filter_tracks)
        left.addWidget(self.search_edit)

        self.library_table = QTableWidget()
        self.library_table.setColumnCount(5)
        self.library_table.setHorizontalHeaderLabels(
            ["Название", "Исполнитель", "Альбом", "Жанр", "Длительность"]
        )
        self.library_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.library_table.doubleClicked.connect(self.play_selected_track)
        left.addWidget(self.library_table)
        layout.addLayout(left, 3)

        center = QVBoxLayout()
        center.addWidget(QLabel("Очередь"))
        self.queue_list = QListWidget()
        self.queue_list.itemDoubleClicked.connect(self.play_queue_item)
        center.addWidget(self.queue_list)
        btn_clear = QPushButton("Очистить")
        btn_clear.clicked.connect(self.vm.clear_queue)
        center.addWidget(btn_clear)
        layout.addLayout(center, 1)

        right = QVBoxLayout()
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(300, 300)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self.cover_label)

        right.addWidget(QLabel("Плейлисты"))
        self.playlist_list = QListWidget()
        self.playlist_list.itemClicked.connect(self.load_playlist)
        right.addWidget(self.playlist_list)

        btn_create = QPushButton("Создать")
        btn_create.clicked.connect(self.create_playlist)
        right.addWidget(btn_create)

        btn_delete = QPushButton("Удалить")
        btn_delete.clicked.connect(self.delete_playlist)
        right.addWidget(btn_delete)

        layout.addLayout(right, 1)

    def build_radio_tab(self):
        page   = QWidget()
        layout = QVBoxLayout(page)
        self.tabs.addTab(page, "Радио")

        self.radio_list = QListWidget()
        self.radio_list.itemDoubleClicked.connect(self.play_radio)
        layout.addWidget(self.radio_list)

        btn_add_radio = QPushButton("Добавить станцию")
        btn_add_radio.clicked.connect(self.add_radio)
        layout.addWidget(btn_add_radio)

        btn_import = QPushButton("Импорт M3U")
        btn_import.clicked.connect(self.import_m3u)
        layout.addWidget(btn_import)

    def build_yandex_tab(self):
        page   = QWidget()
        layout = QVBoxLayout(page)
        self.tabs.addTab(page, "Яндекс Музыка")

        self.yandex_search = QLineEdit()
        self.yandex_search.setPlaceholderText("Поиск в Яндекс Музыке...")
        layout.addWidget(self.yandex_search)

        btn_search = QPushButton("Поиск")
        btn_search.clicked.connect(self.search_yandex)
        layout.addWidget(btn_search)

        btn_likes = QPushButton("Любимые треки")
        btn_likes.clicked.connect(self.show_yandex_likes)
        layout.addWidget(btn_likes)

        btn_chart = QPushButton("Чарты")
        btn_chart.clicked.connect(self.show_yandex_chart)
        layout.addWidget(btn_chart)

        btn_playlists = QPushButton("Мои плейлисты")
        btn_playlists.clicked.connect(self.show_yandex_playlists)
        layout.addWidget(btn_playlists)

        self.yandex_result = QListWidget()
        layout.addWidget(self.yandex_result)

    def build_bottom_bar(self, parent_layout):
        bottom = QVBoxLayout()

        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.sliderReleased.connect(self.seek_track)
        bottom.addWidget(self.progress_slider)

        self.time_label = QLabel("00:00 / 00:00")
        bottom.addWidget(self.time_label)

        controls = QHBoxLayout()

        btn_prev = QPushButton("⏮")
        btn_prev.clicked.connect(self.vm.prev)
        controls.addWidget(btn_prev)

        self.btn_play_pause = QPushButton("▶")
        self.btn_play_pause.clicked.connect(self.vm.toggle_play_pause)
        controls.addWidget(self.btn_play_pause)

        btn_stop = QPushButton("⏹")
        btn_stop.clicked.connect(self.vm.stop)
        controls.addWidget(btn_stop)

        btn_next = QPushButton("⏭")
        btn_next.clicked.connect(self.vm.next)
        controls.addWidget(btn_next)

        self.btn_shuffle = QPushButton("🔀 Shuffle")
        self.btn_shuffle.clicked.connect(self.toggle_shuffle)
        controls.addWidget(self.btn_shuffle)

        self.btn_repeat_track = QPushButton("🔂 Трек")
        self.btn_repeat_track.clicked.connect(self.toggle_repeat_track)
        controls.addWidget(self.btn_repeat_track)

        self.btn_repeat_playlist = QPushButton("🔁 Плейлист")
        self.btn_repeat_playlist.clicked.connect(self.toggle_repeat_playlist)
        controls.addWidget(self.btn_repeat_playlist)

        controls.addWidget(QLabel("🔊"))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setFixedWidth(120)
        self.volume_slider.valueChanged.connect(self.vm.set_volume)
        controls.addWidget(self.volume_slider)

        bottom.addLayout(controls)

        self.now_playing = QLabel("Ничего не воспроизводится")
        bottom.addWidget(self.now_playing)

        parent_layout.addLayout(bottom)

    def update_play_button(self, is_playing):
        self.btn_play_pause.setText("⏸" if is_playing else "▶")

    def apply_theme(self, theme):
        self.setStyleSheet(LIGHT_THEME if theme == "light" else DARK_THEME)

    def load_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку")
        if folder:
            self.vm.scan_folder(folder)
            self.refresh_library()

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть файл", "",
            "Audio (*.mp3 *.wav *.flac *.ogg *.aac)"
        )
        if path:
            self.vm.add_file(path)
            self.refresh_library()

    def refresh_library(self):
        tracks = self.vm.filtered_tracks
        self.library_table.setRowCount(len(tracks))
        for row, track in enumerate(tracks):
            self.library_table.setItem(row, 0, QTableWidgetItem(track.title))
            self.library_table.setItem(row, 1, QTableWidgetItem(track.artist))
            self.library_table.setItem(row, 2, QTableWidgetItem(track.album))
            self.library_table.setItem(row, 3, QTableWidgetItem(track.genre))
            self.library_table.setItem(row, 4, QTableWidgetItem(track.duration_string()))

    def filter_tracks(self):
        text = self.search_edit.text().lower()
        self.vm.filtered_tracks = [
            t for t in self.vm.tracks
            if text in t.title.lower()
            or text in t.artist.lower()
            or text in t.album.lower()
        ]
        self.refresh_library()

    def play_selected_track(self, index):
        track = self.vm.filtered_tracks[index.row()]
        self.vm.add_to_queue_and_play(track)

    def play_queue_item(self, item):
        self.vm.play(self.queue_list.row(item))

    def update_queue(self):
        self.queue_list.clear()
        for track in self.vm.queue:
            self.queue_list.addItem(f"{track.artist} — {track.title}")

    def update_now_playing(self, track):
        self.now_playing.setText(f"♪  {track.artist} — {track.title}")
        if track.cover:
            pix = track.cover.scaled(
                300, 300,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            self.cover_label.setPixmap(pix)
        else:
            self.cover_label.clear()

    def update_progress(self, current, total):
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setMaximum(total if total > 0 else 1)
            self.progress_slider.setValue(current)

        cm, cs = current // 60, current % 60
        tm, ts = total   // 60, total   % 60
        self.time_label.setText(f"{cm:02}:{cs:02} / {tm:02}:{ts:02}")

    def seek_track(self):
        self.vm.seek(self.progress_slider.value())

    def refresh_playlists(self):
        self.playlist_list.clear()
        for name in self.vm.playlists:
            self.playlist_list.addItem(name)

    def create_playlist(self):
        name, ok = QInputDialog.getText(self, "Плейлист", "Название")
        if ok and name:
            self.vm.create_playlist(name)

    def delete_playlist(self):
        item = self.playlist_list.currentItem()
        if item:
            self.vm.delete_playlist(item.text())

    def load_playlist(self, item):
        self.vm.filtered_tracks = self.vm.get_playlist_tracks(item.text())
        self.refresh_library()

    def refresh_radios(self):
        self.radio_list.clear()
        for station in self.vm.radio_stations:
            self.radio_list.addItem(station["name"])

    def play_radio(self, item):
        name = item.text()
        for station in self.vm.radio_stations:
            if station["name"] == name:
                self.vm.play_radio(station["url"], station["name"])
                break

    def add_radio(self):
        name, ok = QInputDialog.getText(self, "Радио", "Название станции")
        if not ok or not name:
            return
        url, ok = QInputDialog.getText(self, "Радио", "URL станции")
        if not ok or not url:
            return
        self.vm.add_radio_station(name, url)

    def import_m3u(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Импорт M3U", "", "M3U (*.m3u *.m3u8)"
        )
        if path:
            self.vm.import_m3u(path)

    def login_yandex(self):
        dlg = LoginDialog()
        if dlg.exec():
            token = dlg.token()
            success = self.vm.login_yandex(token)
            if success:
                QMessageBox.information(self, "Успех", "Авторизация выполнена!")
            else:
                QMessageBox.warning(self, "Ошибка", "Неверный токен. Проверьте и попробуйте снова.")

    def search_yandex(self):
        self.yandex_result.clear()
        text = self.yandex_search.text().strip()
        if not text:
            return
        for track in self.vm.search_yandex(text):
            self.yandex_result.addItem(f"{track.artists_name()} — {track.title}")

    def show_yandex_likes(self):
        self.yandex_result.clear()
        for track in self.vm.get_yandex_likes():
            self.yandex_result.addItem(f"{track.artists_name()} — {track.title}")

    def show_yandex_chart(self):
        self.yandex_result.clear()
        for item in self.vm.get_yandex_chart():
            t = item.track
            self.yandex_result.addItem(f"{t.artists_name()} — {t.title}")

    def show_yandex_playlists(self):
        self.yandex_result.clear()
        for playlist in self.vm.get_yandex_playlists():
            self.yandex_result.addItem(playlist.title)

    def toggle_shuffle(self):
        state = self.vm.toggle_shuffle()
        self.btn_shuffle.setText("🔀 Shuffle ON" if state else "🔀 Shuffle")

    def toggle_repeat_track(self):
        mode = self.vm.toggle_repeat_track()
        if mode == PlayerVM.REPEAT_TRACK:
            self.btn_repeat_track.setText("🔂 Трек ON")
            self.btn_repeat_playlist.setText("🔁 Плейлист")
        else:
            self.btn_repeat_track.setText("🔂 Трек")

    def toggle_repeat_playlist(self):
        mode = self.vm.toggle_repeat_playlist()
        if mode == PlayerVM.REPEAT_PLAYLIST:
            self.btn_repeat_playlist.setText("🔁 Плейлист ON")
            self.btn_repeat_track.setText("🔂 Трек")
        else:
            self.btn_repeat_playlist.setText("🔁 Плейлист")

    def closeEvent(self, event):
        self.vm.save_settings()
        event.accept()

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
