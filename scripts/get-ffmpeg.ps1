# Downloads FFmpeg into tools\ffmpeg, checks it, and keeps only what the app uses.
$ErrorActionPreference = 'Stop'

$url = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-full_build.zip'
$sha256 = 'f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48'
$target = Join-Path (Split-Path $PSScriptRoot) 'tools\ffmpeg'
$zip = Join-Path $target 'download.zip'

New-Item -ItemType Directory -Force $target | Out-Null
Write-Host 'Downloading FFmpeg 9.1 (252 MB)...'
curl.exe --location --fail --retry 3 --silent --show-error --output $zip $url
if ($LASTEXITCODE -ne 0) { throw 'The download failed. Check your connection and run this again.' }

if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $sha256) {
    Remove-Item $zip
    throw 'The downloaded file does not match its published checksum, so it was removed.'
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    foreach ($name in 'ffmpeg.exe', 'ffprobe.exe', 'LICENSE') {
        $entry = $archive.Entries | Where-Object Name -eq $name | Select-Object -First 1
        if (-not $entry) { throw "$name is missing from the download." }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $target $name), $true)
    }
} finally {
    $archive.Dispose()
}
Remove-Item $zip
& (Join-Path $target 'ffmpeg.exe') -hide_banner -version | Select-Object -First 1
