from pathlib import Path
import ctypes
import json
from ctypes import wintypes
import os
import subprocess
import sys
import time

from training_data_sync import start_data_sync


WINDOW_TITLE = 'CA指力训练'
WINDOW_TITLES = {WINDOW_TITLE, '岩力 · 指力训练'}
MUTEX_NAME = 'Local\\GripTrainingWindowStartupV1'
ERROR_ALREADY_EXISTS = 183
user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPVOID, wintypes.UINT]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]


def training_windows():
    """Find our visible Edge app windows, including windows launched by older versions."""
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def inspect(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        klass = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(hwnd, title, len(title))
        user32.GetClassNameW(hwnd, klass, len(klass))
        if title.value in WINDOW_TITLES and klass.value == 'Chrome_WidgetWin_1':
            found.append(hwnd)
        return True

    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumWindows(inspect, 0)
    return found


def already_open(windows):
    if windows:
        user32.ShowWindow(windows[0], 9)  # Restore if minimized.
        user32.SetForegroundWindow(windows[0])
    user32.MessageBoxW(
        None,
        'CA指力训练已经打开，只能同时运行一个窗口。\n\n请使用已打开的窗口；如果已经打开多个，请保留一个并关闭其他窗口，避免占用 USB 串口。',
        'CA指力训练 · 已经打开',
        0x40,
    )


def set_initial_window_size(hwnd):
    work_area = wintypes.RECT()
    if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work_area), 0):
        return
    width = min(1100, work_area.right - work_area.left)
    height = min(760, work_area.bottom - work_area.top)
    left = work_area.left + (work_area.right - work_area.left - width) // 2
    top = work_area.top + (work_area.bottom - work_area.top - height) // 2
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, None, left, top, width, height, 0x0004 | 0x0010)
    # Match the native frame to the light application palette on Windows 11.
    try:
        dwm = ctypes.WinDLL('dwmapi', use_last_error=True)
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPCVOID, wintypes.DWORD]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        light_mode = wintypes.BOOL(False)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(light_mode), ctypes.sizeof(light_mode))
        for attribute, color in ((34, 0xE3E1D4), (35, 0xF0EEE8), (36, 0x463B23)):
            value = wintypes.DWORD(color)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except OSError:
        pass


def keep_window_icon(hwnd, icon_path):
    """Keep native icon handles alive until the Edge app window is closed."""
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    user32.SendMessageTimeoutW.restype = wintypes.LPARAM
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    handles = [user32.LoadImageW(None, str(icon_path), 1, size, size, 0x10) for size in (16, 32)]
    try:
        while user32.IsWindow(hwnd):
            for kind, handle in enumerate(handles):
                if handle:
                    result = ctypes.c_size_t()
                    user32.SendMessageTimeoutW(hwnd, 0x80, kind, handle, 0x2, 500, ctypes.byref(result))
            time.sleep(2)
    finally:
        user32.DestroyIcon.argtypes = [wintypes.HANDLE]
        for handle in handles:
            if handle:
                user32.DestroyIcon(handle)


def main():
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not mutex:
        user32.MessageBoxW(None, '无法检查软件是否已启动，请重试。', 'CA指力训练', 0x10)
        return 1
    duplicate_start = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
    sync_server = None
    try:
        windows = training_windows()
        if duplicate_start or windows:
            already_open(windows)
            return 0

        source = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'GripObsidian.html'
        folder = Path(os.environ['LOCALAPPDATA']) / 'GripLite'
        folder.mkdir(parents=True, exist_ok=True)
        page = folder / 'GripLite.html'
        if getattr(sys, 'frozen', False):
            executable_dir = Path(sys.executable).resolve().parent
            workspace = executable_dir.parent if executable_dir.name.lower() == 'dist' else executable_dir
        else:
            workspace = Path(__file__).resolve().parent
        data_directory = workspace / '训练数据'
        try:
            sync_server, sync_config = start_data_sync(data_directory)
        except (OSError, ValueError):
            sync_config = {'error': True, 'path': str(data_directory)}
        html = source.read_text(encoding='utf-8')
        config_json = json.dumps(sync_config, ensure_ascii=True).replace('<', '\\u003c')
        page.write_text(html.replace('<!--AUTO_DATA_CONFIG-->', '<script id="local-data-config">window.__localSync=' + config_json + ';</script>'), encoding='utf-8')
        icon_source = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets' / 'ca-icon.ico'
        icon = folder / 'ca-icon.ico'
        icon.write_bytes(icon_source.read_bytes())
        candidates = [
            Path(os.environ.get('PROGRAMFILES(X86)', '')) / 'Microsoft/Edge/Application/msedge.exe',
            Path(os.environ.get('PROGRAMFILES', '')) / 'Microsoft/Edge/Application/msedge.exe',
            Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/Edge/Application/msedge.exe',
        ]
        edge = next((p for p in candidates if p.is_file()), None)
        if not edge:
            user32.MessageBoxW(None, '未找到 Microsoft Edge，请先安装 Edge 浏览器。', 'CA指力训练', 0x10)
            return 1
        subprocess.Popen([str(edge), '--app=' + page.as_uri(), '--window-size=1100,760'], close_fds=True)
        # Keep the mutex while Edge creates its window so fast double-clicks cannot race.
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            opened = training_windows()
            if opened:
                set_initial_window_size(opened[0])
                keep_window_icon(opened[0], icon)
                break
            time.sleep(0.2)
        return 0
    finally:
        if sync_server is not None:
            sync_server.shutdown()
            sync_server.server_close()
        kernel32.CloseHandle(mutex)


if __name__ == '__main__':
    sys.exit(main())
