@echo off
echo =======================================================
echo Pushing Aequlvion Clinic Management System to GitHub...
echo =======================================================
git push -u origin main
if %errorlevel% neq 0 (
    echo.
    echo [NOTE] Agar authentication fail hua, toh GitHub Personal Access Token (PAT) use karein:
    echo git remote set-url origin https://YOUR_TOKEN@github.com/Ankitshaw9932/aequlvion-clinic-management-system.git
    echo git push -u origin main
) else (
    echo.
    echo [SUCCESS] Sabhi files GitHub main branch me push ho gayi hain!
)
pause
