$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$py = Join-Path $PSScriptRoot 'research\build\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) {
    python -m venv research/build
    if ($LASTEXITCODE -ne 0) { throw 'Creating build environment failed' }
}
& $py -c "import PyInstaller, xxhash"
if ($LASTEXITCODE -ne 0) {
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Installing dependencies failed' }
}
$env:PYTHONPATH = Join-Path $PSScriptRoot 'app'
& $py -m unittest discover -s tests -p test_paths.py
if ($LASTEXITCODE -ne 0) { throw 'Path checks failed' }
$name = 'Granblue Fantasy Relink'
& $py -m PyInstaller --onefile --windowed --noconfirm --noupx --name $name --icon "$PSScriptRoot\app\ui\game.ico" --version-file "$PSScriptRoot\app\version_info.txt" --distpath . --workpath research/package --specpath research --add-data "$PSScriptRoot\app\data;data" --add-data "$PSScriptRoot\app\ui;ui" "$PSScriptRoot\app\main.py"
if ($LASTEXITCODE -ne 0) { throw 'Package failed' }
$check = Start-Process -FilePath (Join-Path $PSScriptRoot "$name.exe") -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
if ($check.ExitCode -ne 0) { throw 'Packaged check failed. See editor.log.' }
Write-Output 'Packaged smoke check passed.'
