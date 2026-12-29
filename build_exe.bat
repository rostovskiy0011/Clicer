@echo off
chcp 65001 >nul
echo ============================================================
echo   Сборка AutoClicker Pro в один exe-файл
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ОШИБКА] Не найден python. Установите Python 3.8+ и добавьте в PATH.
    pause
    exit /b 1
)

echo [1/2] Устанавливаем зависимости...
python -m pip install --upgrade pyinstaller pynput
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить зависимости.
    pause
    exit /b 1
)

echo.
echo [2/2] Сбираем AutoClickerPro.exe...
python -m PyInstaller --onefile --windowed --name AutoClickerPro autoclicker.py
if errorlevel 1 (
    echo [ОШИБка] Сборка не завершилась успешно.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Готово! Файл: dist\AutoClickerPro.exe
echo ============================================================
pause
