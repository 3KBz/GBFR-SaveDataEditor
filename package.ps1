param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
if (-not $SkipBuild) { & (Join-Path $PSScriptRoot 'build.ps1') }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$entries = @('Granblue Fantasy Relink.exe', 'portable/README.txt','因子技能对照表.md')
$entries += @('Cinzel-Decorative-OFL','GBFR-TOOL','GBFRDataTools','PyInstaller','python-xxhash','Python','RelinkSaveForge') |
    ForEach-Object { "licenses/$_.txt" }
$out = Join-Path $PSScriptRoot 'Granblue Fantasy Relink-portable.zip'
$tmp = "$out.$([guid]::NewGuid()).tmp"
try {
    $zip = [System.IO.Compression.ZipFile]::Open($tmp, 'Create')
    try {
        foreach ($entry in $entries) {
            $src = Join-Path $PSScriptRoot $entry
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $src, $entry.Replace('portable/', ''))
        }
    } finally { $zip.Dispose() }
    Move-Item -LiteralPath $tmp -Destination $out -Force
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
}
Get-FileHash -LiteralPath $out -Algorithm SHA256
