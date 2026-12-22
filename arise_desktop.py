#!/usr/bin/env python3
"""Desktop launcher for Shadow (Next.js + PySide6 QtWebEngine)."""

from __future__ import annotations

import argparse
import atexit
from collections import deque
from collections.abc import Callable
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 3456
PORT_RANGE = range(DEFAULT_PORT, DEFAULT_PORT + 20)
APP_STORAGE_DIR = Path.home() / '.local' / 'share' / 'shadow-desktop'


def build_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_bins = [
        str(Path.home() / '.local' / 'bin'),
        str(PROJECT_ROOT / 'node_modules' / '.bin'),
    ]
    current_path = env.get('PATH', '')
    parts = [p for p in current_path.split(os.pathsep) if p]
    for bin_dir in reversed(extra_bins):
        if bin_dir not in parts:
            parts.insert(0, bin_dir)
    env['PATH'] = os.pathsep.join(parts)
    return env


def find_node_and_next(env: dict[str, str]) -> tuple[str, Path]:
    node_bin = shutil.which('node', path=env.get('PATH'))
    if not node_bin:
        candidate = Path.home() / '.local' / 'bin' / 'node'
        if candidate.is_file():
            node_bin = str(candidate)
    if not node_bin:
        raise RuntimeError('Node.js binary not found. Install Node.js or add it to PATH.')

    next_cli = PROJECT_ROOT / 'node_modules' / 'next' / 'dist' / 'bin' / 'next'
    if not next_cli.is_file():
        raise RuntimeError(f'Next.js CLI not found at {next_cli}. Run "corepack pnpm install" first.')

    return node_bin, next_cli


def is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(('127.0.0.1', port)) != 0


def choose_port(preferred: int | None) -> int:
    if preferred is not None:
        if is_port_free(preferred):
            return preferred
        raise RuntimeError(f'Port {preferred} is already in use.')

    for port in PORT_RANGE:
        if is_port_free(port):
            return port

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def ensure_production_build(node_bin: str, next_cli: Path, env: dict[str, str], force: bool) -> None:
    build_id = PROJECT_ROOT / '.next' / 'BUILD_ID'
    if build_id.is_file() and not force:
        return

    print('Building Shadow for desktop...', flush=True)
    result = subprocess.run(
        [node_bin, str(next_cli), 'build'],
        cwd=PROJECT_ROOT,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError('Next.js production build failed. Try "arise --dev" or run "corepack pnpm build".')


def start_next_server(
    node_bin: str,
    next_cli: Path,
    env: dict[str, str],
    port: int,
    dev: bool,
) -> tuple[subprocess.Popen[str], deque[str]]:
    mode_arg = 'dev' if dev else 'start'
    cmd = [node_bin, str(next_cli), mode_arg, '-H', '127.0.0.1', '-p', str(port)]
    logs: deque[str] = deque(maxlen=120)

    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )

    def drain_output() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            logs.append(line.rstrip())

    thread = threading.Thread(target=drain_output, daemon=True)
    thread.start()
    return proc, logs


def wait_for_server(proc: subprocess.Popen[str], port: int, logs: deque[str], timeout_s: float = 30.0) -> None:
    url = f'http://127.0.0.1:{port}/api/settings/api-key'
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            tail = '\n'.join(logs)
            raise RuntimeError(f'Shadow server exited early (code {proc.returncode}).\n{tail}')
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status < 500:
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(0.15)

    tail = '\n'.join(logs)
    raise RuntimeError(f'Timed out waiting for Shadow server on port {port}.\n{tail}')


def stop_server(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError:
        proc.terminate()

    try:
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            proc.kill()


def launch_qt_window(url: str, port: int, devtools: bool, on_quit: Callable[[], None]) -> int:
    from PySide6.QtCore import QTimer, QUrl, Qt
    from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QMainWindow

    app = QApplication([sys.argv[0]])
    app.setApplicationName('Shadow')
    app.setApplicationDisplayName('Shadow')
    app.setDesktopFileName('arise')

    icon = QIcon()
    for icon_rel in ('public/icon-dark-32x32.png', 'public/apple-icon.png', 'public/shadow-crest.png'):
        icon_path = PROJECT_ROOT / icon_rel
        if icon_path.is_file():
            icon.addFile(str(icon_path))
    if not icon.isNull():
        app.setWindowIcon(icon)

    APP_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    profile = QWebEngineProfile('shadow', app)
    profile.setPersistentStoragePath(str(APP_STORAGE_DIR / 'storage'))
    profile.setCachePath(str(APP_STORAGE_DIR / 'cache'))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)

    class ExternalLinkPage(QWebEnginePage):
        """Captures target=_blank navigations and hands them to the OS browser."""

        def acceptNavigationRequest(self, target_url: QUrl, nav_type, is_main_frame: bool) -> bool:
            if target_url.scheme() in ('http', 'https'):
                QDesktopServices.openUrl(target_url)
            QTimer.singleShot(0, self.deleteLater)
            return False

    class ShadowPage(QWebEnginePage):
        def acceptNavigationRequest(self, target_url: QUrl, nav_type, is_main_frame: bool) -> bool:
            if is_main_frame and target_url.scheme() in ('http', 'https'):
                is_local = target_url.host() in ('127.0.0.1', 'localhost') and target_url.port() == port
                if not is_local:
                    QDesktopServices.openUrl(target_url)
                    return False
            return super().acceptNavigationRequest(target_url, nav_type, is_main_frame)

        def createWindow(self, window_type):
            return ExternalLinkPage(profile, self)

    window = QMainWindow()
    window.setWindowTitle('Shadow — Arise')
    window.setStyleSheet('background-color: #0b0b0f;')
    if not icon.isNull():
        window.setWindowIcon(icon)

    view = QWebEngineView(window)
    page = ShadowPage(profile, view)
    page.setBackgroundColor(QColor('#0b0b0f'))

    def handle_permission(origin: QUrl, feature: QWebEnginePage.Feature) -> None:
        is_local = origin.host() in ('127.0.0.1', 'localhost') and origin.port() == port
        if is_local and feature == QWebEnginePage.Feature.MediaAudioCapture:
            page.setFeaturePermission(
                origin,
                feature,
                QWebEnginePage.PermissionPolicy.PermissionGrantedByUser,
            )
        else:
            page.setFeaturePermission(
                origin,
                feature,
                QWebEnginePage.PermissionPolicy.PermissionDeniedByUser,
            )

    page.featurePermissionRequested.connect(handle_permission)
    view.setPage(page)

    settings = view.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

    view.titleChanged.connect(lambda title: window.setWindowTitle(title or 'Shadow — Arise'))
    window.setCentralWidget(view)

    screen = app.primaryScreen()
    if screen is not None:
        avail = screen.availableGeometry()
        width = min(1240, max(900, int(avail.width() * 0.78)))
        height = min(840, max(640, int(avail.height() * 0.84)))
        window.resize(width, height)
        window.move(
            avail.x() + (avail.width() - width) // 2,
            avail.y() + (avail.height() - height) // 2,
        )
    else:
        window.resize(1200, 820)
    window.setMinimumSize(820, 600)

    reload_action = QAction('Reload', window)
    reload_action.setShortcuts([QKeySequence('Ctrl+R'), QKeySequence('F5')])
    reload_action.triggered.connect(view.reload)
    window.addAction(reload_action)

    quit_action = QAction('Quit', window)
    quit_action.setShortcut(QKeySequence('Ctrl+Q'))
    quit_action.triggered.connect(app.quit)
    window.addAction(quit_action)

    devtools_view: QWebEngineView | None = None
    if devtools:
        devtools_view = QWebEngineView()
        devtools_view.setWindowTitle('Shadow DevTools')
        devtools_view.resize(960, 700)
        page.setDevToolsPage(devtools_view.page())
        devtools_view.show()

    # Let Python handle Ctrl+C while the Qt event loop runs.
    sigint_timer = QTimer(app)
    sigint_timer.setInterval(200)
    sigint_timer.timeout.connect(lambda: None)
    sigint_timer.start()

    def handle_sigint(_signum, _frame) -> None:
        app.quit()

    signal.signal(signal.SIGINT, handle_sigint)
    signal.signal(signal.SIGTERM, handle_sigint)
    app.aboutToQuit.connect(on_quit)

    view.load(QUrl(url))
    window.show()
    window.raise_()
    window.activateWindow()
    exit_code = app.exec()
    if devtools_view is not None:
        devtools_view.close()
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='arise', description='Launch Shadow as a desktop application.')
    parser.add_argument('--dev', action='store_true', help='Run Next.js dev server instead of production start.')
    parser.add_argument('--build', action='store_true', help='Rebuild Next.js before launching.')
    parser.add_argument('--port', type=int, default=None, help=f'Local server port (default tries {DEFAULT_PORT}+).')
    parser.add_argument('--browser', action='store_true', help='Open in default browser instead of desktop window.')
    parser.add_argument('--devtools', action='store_true', help='Show Qt WebEngine DevTools window.')
    args = parser.parse_args(argv)

    env = build_env()
    proc: subprocess.Popen[str] | None = None

    def cleanup() -> None:
        stop_server(proc)

    atexit.register(cleanup)

    try:
        node_bin, next_cli = find_node_and_next(env)
        port = choose_port(args.port)
        if not args.dev:
            ensure_production_build(node_bin, next_cli, env, force=args.build)

        print(f'Awakening Shadow on http://127.0.0.1:{port} ...', flush=True)
        proc, logs = start_next_server(node_bin, next_cli, env, port, dev=args.dev)
        wait_for_server(proc, port, logs)
        url = f'http://127.0.0.1:{port}'

        if args.browser:
            import webbrowser

            webbrowser.open(url)
            print(f'Shadow is running at {url}. Press Ctrl+C to stop.', flush=True)
            try:
                return proc.wait()
            except KeyboardInterrupt:
                return 0

        return launch_qt_window(url, port=port, devtools=args.devtools, on_quit=cleanup)
    except Exception as exc:
        print(f'Failed to launch Shadow: {exc}', file=sys.stderr)
        return 1
    finally:
        cleanup()


if __name__ == '__main__':
    raise SystemExit(main())
