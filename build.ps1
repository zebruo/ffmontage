# Construit la Table de montage :
#   dist\TableDeMontage\                    le dossier de l'application (TableDeMontage.exe, lanceur.exe, bin\ffmpeg.exe)
#   dist\TableDeMontage-portable.zip        la version portable (avec portable.txt : données à côté de l'exe)
#   dist\TableDeMontage-setup-<version>.exe l'installateur, si Inno Setup 6 est installé
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = ".\.venv\Scripts\python.exe"
$version = & $python -c "from tablemontage import VERSION; print(VERSION)"
Write-Host "Table de montage $version"

& $python -m pip install --quiet --disable-pip-version-check -r requirements.txt pyinstaller
& $python -m PyInstaller --noconfirm --clean TableDeMontage.spec

# ffmpeg et ffprobe à côté de l'exe (ceux du PATH)
$app = "dist\TableDeMontage"
New-Item -ItemType Directory -Force "$app\bin" | Out-Null
foreach ($outil in "ffmpeg", "ffprobe") {
    $source = (Get-Command $outil -ErrorAction SilentlyContinue).Source
    if ($source) { Copy-Item $source "$app\bin\" -Force } else { Write-Warning "$outil introuvable dans le PATH : à copier dans $app\bin" }
}
Copy-Item README.md, README.fr.md, LICENSE "$app\" -Force

# licences : la notice des composants et les textes (licences\), puis pour le ffmpeg copié sa configuration et
# l'adresse de ses sources
New-Item -ItemType Directory -Force "$app\licences" | Out-Null
Copy-Item licences\*.txt "$app\licences\" -Force
# Python et les paquets embarqués : leurs textes tels qu'installés, et les versions
& $python outils\licences.py "$app\licences"
if ($LASTEXITCODE) { throw "licences des paquets : voir le message ci-dessus" }
$ffmpeg = "$app\bin\ffmpeg.exe"
if (Test-Path $ffmpeg) {
    # le README.txt livré avec les constructions de gyan.dev donne le commit des sources
    $lisezmoi = Join-Path (Split-Path (Split-Path (Get-Command ffmpeg).Source)) "README.txt"
    if (Test-Path $lisezmoi) { Copy-Item $lisezmoi "$app\licences\ffmpeg-construction.txt" -Force }
    else { Write-Warning "README.txt de ffmpeg introuvable : indiquer dans $app\licences l'adresse de ses sources" }
    Add-Content "$app\licences\ffmpeg.txt" -Encoding utf8 -Value (@("", "Version et configuration / version and configuration :") + (& $ffmpeg -hide_banner -version))
}

# version portable
Set-Content "$app\portable.txt" "Présence de ce fichier : les aperçus et préférences sont rangés dans le dossier « donnees »." -Encoding utf8
Compress-Archive -Path "$app\*" -DestinationPath "dist\TableDeMontage-portable.zip" -Force
Remove-Item "$app\portable.txt"

# installateur
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) { & $iscc "/DVersion=$version" setup.iss } else { Write-Host "Inno Setup 6 non installé : pas d'installateur (https://jrsoftware.org/isinfo.php)." }
